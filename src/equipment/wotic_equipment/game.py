# -*- coding: utf-8 -*-
"""Connects the transfer logic to the running client.

The only module of this mod that talks to the game. Game modules are
imported inside the functions, so the package can be imported (and tested)
without the client. What it uses, all checked against client 2.4.2.1:

- reading: IItemsCache (vehicles, devices), IWotPlusController (free
  demounting), CurrentVehicle.g_currentVehicle
- acting, like the game's own menus:
    switch setup  ActionsFactory CHANGE_SETUP_EQUIPMENTS_INDEX
    demount       ActionsFactory REMOVE_OPT_DEVICE, everywhere=True
                  (the "Demount" entry of the tank setup context menu)
    install       Inventory.equipOptionalDevice, the request behind the
                  game's OptDeviceInstaller; installs from the depot and
                  never buys (see _install_request)
- crew: gui.shared.event_dispatcher.showChangeCrewMember (what the garage
  crew widget calls), AccountSettings filter TANKMEN_LIST, and
  MemberChangeView._getDefaultFilters (wrapped to add the role filter)
- test hotkeys: gui.InputHandler.g_instance.onKeyDown

Before each step the current state is read again: if a tank got locked, a
device moved, or removal stopped being free, the step is refused and
nothing is paid.
"""
from __future__ import absolute_import, division, print_function

import logging

from . import LOGGER_NAME, crew, debug, game_read, transfer

_logger = logging.getLogger(LOGGER_NAME)

#: Seconds to wait for the client to show the result of the previous request.
SYNC_TIMEOUT = 10.0
#: Seconds after which a role filter armed by open_crew_change() is dropped
#: if no crew-member window picked it up.
ROLE_FILTER_TIMEOUT = 5.0

_state = {'subscribed': False, 'options': [], 'target_inv_id': None, 'run': None,
          'crew_role_pending': False, 'crew_patch': None}


# --- Reading ---------------------------------------------------------------

def items_cache():
    """The client's IItemsCache service."""
    from helpers import dependency
    from skeletons.gui.shared import IItemsCache
    return dependency.instance(IItemsCache)


_items_cache = items_cache


def _wot_plus():
    from helpers import dependency
    from skeletons.gui.game_control import IWotPlusController
    return dependency.instance(IWotPlusController)


def garage_vehicle():
    """The vehicle selected in the garage, or None outside the garage."""
    import BigWorld
    from CurrentVehicle import g_currentVehicle
    if type(BigWorld.player()).__name__ != 'PlayerAccount':
        return None
    if not g_currentVehicle.isPresent():
        return None
    return g_currentVehicle.item


def scan(target):
    """[(empty slot index, [DeviceSources, ...]), ...] for the target's active setup."""
    from gui.shared.utils.requesters import REQ_CRITERIA
    items = _items_cache().items
    vehicles = list(items.getVehicles(REQ_CRITERIA.INVENTORY).values())
    infos, devices, device_items = game_read.read_garage(vehicles, items, _wot_plus())
    return [(slot, transfer.find_sources(target.invID, infos, devices,
                                         _fits(device_items, target, slot)))
            for slot in game_read.empty_slots(target)]


def scan_all(target):
    """[DeviceSources, ...] for every device on the other tanks, whichever slot.

    For the tank setup button: the game's own card list already decides which
    devices fit; the exact slot is checked again when a device is taken.
    """
    from gui.shared.utils.requesters import REQ_CRITERIA
    items = _items_cache().items
    vehicles = list(items.getVehicles(REQ_CRITERIA.INVENTORY).values())
    infos, devices, _ = game_read.read_garage(vehicles, items, _wot_plus())
    return transfer.find_sources(target.invID, infos, devices, lambda int_cd: True)


def _fits(device_items, target, slot):
    def may_install(int_cd):
        return game_read.fits_slot(device_items[int_cd], target, slot)
    return may_install


def device_item(int_cd):
    """The client's item for a device type (with its depot count), or None."""
    return _items_cache().items.getItemByCD(int_cd)


def when_in_depot(int_cd, then, timeout=SYNC_TIMEOUT):
    """then(True) once at least one device of that type is in the depot (as the
    client shows it); then(False) if that does not happen in time."""
    def ready():
        item = device_item(int_cd)
        return item is not None and item.inventoryCount >= 1
    _wait_until(ready, then, timeout)


def push_message(text, error=False):
    """Show a notification in the game's message area."""
    from gui import SystemMessages
    kind = SystemMessages.SM_TYPE.Error if error else SystemMessages.SM_TYPE.Information
    SystemMessages.pushMessage(text, type=kind)


# --- Acting ----------------------------------------------------------------

def start_transfer(source, target_inv_id, target_slot, on_finished=None, install=True):
    """Move source's device into target_slot of the target tank.

    install=False stops when the device is in the depot (see plan_transfer).
    Returns the TransferRun; on_finished(TransferReport) is called at the end.
    """
    steps = transfer.plan_transfer(source, target_inv_id, target_slot, install=install)

    def finished(report):
        log = _logger.info if report.succeeded else _logger.warning
        for line in debug.format_report(report):
            log('%s', line)
        if on_finished is not None:
            on_finished(report)

    run = transfer.TransferRun(steps, _run_step, finished)
    run.start()
    return run


def _run_step(step, done):
    def go(ready):
        if not ready:
            _logger.warning('%r: the client did not show the expected state within %ss',
                            step, SYNC_TIMEOUT)
            done(False)
            return
        try:
            request = _make_request(step)
        except transfer.TransferError as error:
            _logger.warning('%r refused: %s', step, error)
            done(False)
            return
        except Exception:
            _logger.exception('%r: preparing the request failed', step)
            done(False)
            return
        _await(request, done)

    _wait_until(lambda: _is_ready(step), go)


def _is_ready(step):
    """Has the client caught up with the previous step? (Its item cache syncs
    a moment after the server answers.)"""
    items = _items_cache().items
    vehicle = items.getVehicle(step.vehicle_inv_id)
    if vehicle is None:
        return True  # _make_request reports the missing tank
    if isinstance(step, transfer.Demount):
        return vehicle.optDevices.setupLayouts.layoutIndex == step.setup_index
    if isinstance(step, transfer.Install):
        item = items.getItemByCD(step.device_cd)
        return item is not None and item.inventoryCount >= 1
    return True


def _make_request(step):
    """Check the step against the current state and return a function that
    starts the game request (adisp style). Raises TransferError if the step
    must not run."""
    from gui.shared.gui_items.items_actions import factory as actions
    items = _items_cache().items
    vehicle = items.getVehicle(step.vehicle_inv_id)
    if vehicle is None or not vehicle.isInInventory:
        raise transfer.TransferError('tank %d is no longer in the garage' % step.vehicle_inv_id)
    state = game_read.vehicle_state(vehicle)
    if state != transfer.AVAILABLE:
        raise transfer.TransferError('%s is %s' % (vehicle.shortUserName, state))
    layouts = vehicle.optDevices.setupLayouts

    if isinstance(step, transfer.SwitchSetup):
        if layouts.layoutIndex == step.setup_index:
            return lambda: (lambda callback: callback(True))
        action = actions.getAction(actions.CHANGE_SETUP_EQUIPMENTS_INDEX, vehicle,
                                   layouts.groupID, step.setup_index)
        return lambda: actions.asyncDoAction(action)

    if isinstance(step, transfer.Demount):
        if layouts.layoutIndex != step.setup_index:
            raise transfer.TransferError('setup %d of %s is not active'
                                         % (step.setup_index + 1, vehicle.shortUserName))
        item = vehicle.optDevices.installed[step.slot_index]
        if item is None or item.intCD != step.device_cd:
            raise transfer.TransferError('the device is no longer in slot %d of %s'
                                         % (step.slot_index + 1, vehicle.shortUserName))
        if not game_read.read_device(item, items, _wot_plus()).free_removal:
            raise transfer.TransferError('removing %s is no longer free' % item.userName)
        action = actions.getAction(actions.REMOVE_OPT_DEVICE, vehicle, item, step.slot_index,
                                   False, forFitting=False, everywhere=True)
        return lambda: actions.asyncDoAction(action)

    if isinstance(step, transfer.Install):
        if vehicle.optDevices.installed[step.slot_index] is not None:
            raise transfer.TransferError('slot %d of %s is no longer empty'
                                         % (step.slot_index + 1, vehicle.shortUserName))
        item = items.getItemByCD(step.device_cd)
        if item is None or item.inventoryCount < 1:
            raise transfer.TransferError('the device is not in the depot (the mod never buys)')
        if not game_read.fits_slot(item, vehicle, step.slot_index):
            raise transfer.TransferError('%s does not fit slot %d of %s'
                                         % (item.userName, step.slot_index + 1,
                                            vehicle.shortUserName))
        return _install_request(vehicle, item, step.slot_index)

    raise transfer.TransferError('unknown step %r' % (step,))


def _install_request(vehicle, item, slot_index):
    """Install a device from the depot into a slot of the active setup.

    Sends the client's own request, Inventory.equipOptionalDevice, exactly as
    the game's OptDeviceInstaller(install=True) would: this setup only, not a
    paid operation, no demounting kit. OptDeviceInstaller itself cannot be
    used: in client 2.4.2.1 its install branch builds a confirmation text from
    a string resource (dialogs.confirmationNotRemovable) that no longer
    exists, and raises AttributeError. _make_request has already checked the
    tank, the slot, the depot and the compatibility; the server checks again.
    """
    import BigWorld
    from gui import SystemMessages
    inv_id, int_cd = vehicle.invID, item.intCD
    names = (item.userName, vehicle.shortUserName)

    def request(callback):
        def on_response(code, ext=None):
            ok = code >= 0
            if ok:
                SystemMessages.pushMessage('%s installed on %s.' % names,
                                           type=SystemMessages.SM_TYPE.Information)
            else:
                _logger.warning('installing %s on %s: server answered %r', names[0], names[1], code)
                SystemMessages.pushMessage('Could not install %s on %s.' % names,
                                           type=SystemMessages.SM_TYPE.Error)
            callback(ok)
        BigWorld.player().inventory.equipOptionalDevice(
            inv_id, int_cd, slot_index, False, False, on_response, False)
    return lambda: request


def _await(request, done):
    from adisp import adisp_process

    @adisp_process
    def wait():
        ok = yield request()
        done(bool(ok))
    wait()


def _wait_until(ready, then, timeout=SYNC_TIMEOUT):
    """Call then(True) as soon as ready() is true, checking after every item
    cache sync; then(ready()) after the timeout."""
    if ready():
        then(True)
        return
    import BigWorld
    cache = _items_cache()
    state = {'finished': False, 'timer': None}

    def finish(ok):
        if state['finished']:
            return
        state['finished'] = True
        cache.onSyncCompleted -= on_sync
        if state['timer'] is not None:
            BigWorld.cancelCallback(state['timer'])
            state['timer'] = None
        then(ok)

    def on_sync(*_):
        if ready():
            finish(True)

    def on_timeout():
        state['timer'] = None
        finish(ready())

    cache.onSyncCompleted += on_sync
    state['timer'] = BigWorld.callback(timeout, on_timeout)


# --- Tank setup button (Gameface UI) -----------------------------------------

def install_setup_ui():
    """Add the "take from a tank" button to the tank setup screen."""
    from . import setup_ui
    setup_ui.install()


def uninstall_setup_ui():
    from . import setup_ui
    setup_ui.uninstall()


# --- Crew: the game's crew-member window, filtered ---------------------------

def open_crew_change(vehicle_inv_id, seat_index):
    """Open the game's crew-member window for one seat, showing tankmen on
    other tanks of that seat's role.

    The location filter is the window's own remembered filter: it stays on
    "in tank" afterwards until changed in the window, as with any filter
    change made there. The role filter applies only to this opening.
    """
    import BigWorld
    from account_helpers.AccountSettings import AccountSettings, TANKMEN_LIST
    from gui.shared.event_dispatcher import showChangeCrewMember
    AccountSettings.setFilter(TANKMEN_LIST,
                              crew.with_location_in_tank(AccountSettings.getFilter(TANKMEN_LIST)))
    _state['crew_role_pending'] = _state['crew_patch'] is not None
    BigWorld.callback(ROLE_FILTER_TIMEOUT, _drop_pending_role_filter)
    showChangeCrewMember(seat_index, vehicle_inv_id)


def _drop_pending_role_filter():
    _state['crew_role_pending'] = False


def install_crew_role_filter():
    """Wrap MemberChangeView._getDefaultFilters so that a window opened by
    open_crew_change() also filters by the seat's role. Windows opened by the
    game itself are not affected. Any error falls back to the game's filters."""
    from gui.impl.lobby.crew.member_change_view import MemberChangeView
    if _state['crew_patch'] is not None:
        return
    original = MemberChangeView._getDefaultFilters

    def _getDefaultFilters(self):
        filters = original(self)
        try:
            if _state['crew_role_pending']:
                _state['crew_role_pending'] = False
                self._wotic_role_filter = True
            if getattr(self, '_wotic_role_filter', False):
                role = getattr(self, '_MemberChangeView__requiredRole', None)
                if role:
                    return crew.with_role(filters, role)
        except Exception:
            _logger.exception('role filter failed; using the game\'s filters')
        return filters

    MemberChangeView._getDefaultFilters = _getDefaultFilters
    _state['crew_patch'] = (MemberChangeView, original)


def uninstall_crew_role_filter():
    if _state['crew_patch'] is not None:
        view_class, original = _state['crew_patch']
        view_class._getDefaultFilters = getattr(original, '__func__', original)
        _state['crew_patch'] = None
        _state['crew_role_pending'] = False


# --- Test hotkeys (until the UI exists) ------------------------------------

def install_debug_hotkeys():
    """Ctrl+Alt+Shift+F11: list sources for the selected tank's empty slots in
    game.log. Ctrl+Alt+Shift+1..9: move the device with that number.
    Ctrl+Alt+Shift+F12: open the crew-member window for the first empty seat."""
    from gui import InputHandler
    if not _state['subscribed']:
        InputHandler.g_instance.onKeyDown += _on_key_down
        _state['subscribed'] = True


def uninstall_debug_hotkeys():
    from gui import InputHandler
    if _state['subscribed']:
        InputHandler.g_instance.onKeyDown -= _on_key_down
        _state['subscribed'] = False


def _on_key_down(event):
    try:
        _handle_key(event)
    except Exception:
        _logger.exception('test hotkey failed')


def _handle_key(event):
    if event.isRepeatedEvent():
        return
    if not (event.isCtrlDown() and event.isAltDown() and event.isShiftDown()):
        return
    import Keys
    if event.key == Keys.KEY_F11:
        debug_scan()
        return
    if event.key == Keys.KEY_F12:
        debug_crew()
        return
    for number in range(1, debug.MAX_OPTIONS + 1):
        if event.key == getattr(Keys, 'KEY_%d' % number):
            debug_transfer(number)
            return


def debug_scan():
    target = garage_vehicle()
    if target is None:
        _logger.info('Open the garage and select a tank first.')
        return
    result = scan(target)
    options = debug.number_options(result)
    _state['options'] = options
    _state['target_inv_id'] = target.invID
    for line in debug.format_scan(target.shortUserName, result, options):
        _logger.info('%s', line)


def debug_crew():
    target = garage_vehicle()
    if target is None:
        _logger.info('Open the garage and select a tank first.')
        return
    seats = crew.empty_seats(target.crew)
    if not seats:
        _logger.info('%s has no empty crew seat.', target.shortUserName)
        return
    role = target.descriptor.type.crewRoles[seats[0]][0]
    _logger.info('Opening the crew window for %s, seat %d (%s).',
                 target.shortUserName, seats[0] + 1, role)
    open_crew_change(target.invID, seats[0])


def debug_transfer(number):
    run = _state['run']
    if run is not None and not run.finished:
        _logger.info('A transfer is still running.')
        return
    target = garage_vehicle()
    if target is None:
        _logger.info('Open the garage and select a tank first.')
        return
    chosen = [option for option in _state['options'] if option.number == number]
    if not chosen or _state['target_inv_id'] != target.invID:
        _logger.info('No option %d for this tank: press Ctrl+Alt+Shift+F11 first.', number)
        return
    option = debug.find_available(scan(target), chosen[0].key())
    if option is None:
        _logger.info('Option %d is no longer available: press Ctrl+Alt+Shift+F11 again.', number)
        return
    _logger.info('Moving %s', debug.describe(option.source))
    _state['run'] = start_transfer(option.source, target.invID, option.target_slot)
