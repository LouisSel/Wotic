# -*- coding: utf-8 -*-
"""The "take from a tank" button on the equipment cards (Gameface).

Where the equipment list lives in client 2.4.2.1:
- Hangar loadout (the normal way: hangar -> equipment). The hangar page
  (RandomHangar, R.views.mono.hangar.main) has a LoadoutPresenter with an
  EquipmentsPresenter child. We wrap EquipmentsPresenter._initChildren and
  register our view as one more child component (see attach_child), so it
  becomes a sub view of the hangar page like the game's own components.
- The older tank setup screen (HangarAmmunitionSetupView) still exists in
  the client; it is hooked too (in its _onLoading), in case a game mode
  still uses it.

Our child view shows nothing itself; its model carries the data. Its model
calls OpenWG.Gameface's gf_mod_inject. That library's injector, running in
every Gameface page, then loads EquipmentTransfer.js/.css into the page
holding the cards. The script adds the button and the dropdown of tanks.

- Python -> page: "sources" (JSON, see ui_data.py) and "busy".
- Page -> Python: "onTake" {intCD, vehicleInvID}; "onLog" {text} (written
  to game.log, so the page's progress can be checked there).
- Taking a device: demount it from the chosen tank (transfer.py, via
  game.py), wait until it is in the depot, then select it into the open
  slot, as if the player had clicked the card. The player confirms with the
  game's own Apply button.

Needs the OpenWG.Gameface mod (net.openwg.gameface_*.wotmod, MIT).
"""
from __future__ import absolute_import, division, print_function

import logging
import weakref
from functools import partial

from . import LOGGER_NAME, game, game_read, ui_data

_logger = logging.getLogger(LOGGER_NAME)

#: Name under which the page script finds our model (EquipmentTransfer.js).
FEATURE = 'WoticEquipmentTransfer'
_BASE_URL = 'coui://gui/gameface/mods/wotic/equipment/'
STYLES = [_BASE_URL + 'EquipmentTransfer.css']
MODULES = [_BASE_URL + 'EquipmentTransfer.js']
#: TankSetupConstants.OPT_DEVICES: the equipment section of the old screen.
OPT_DEVICES = 'optDevices'
#: Seconds to wait after an item cache sync before rebuilding the data.
REFRESH_DELAY = 0.2

#: (module, class, method to wrap, section adapter name)
HOOK_TARGETS = (
    ('gui.impl.lobby.hangar.presenters.equipments_presenter', 'EquipmentsPresenter',
     '_initChildren', 'PresenterSection'),
    ('gui.impl.lobby.tank_setup.ammunition_setup.hangar', 'HangarAmmunitionSetupView',
     '_onLoading', 'OldScreenSection'),
)

_state = {'patches': []}


def layout_id():
    """Resource id of our (invisible) layout, declared in
    gui/gen_resources/com.wotic.equipment.json inside the package."""
    from gui.impl.gen import R
    return R.mods.wotic.equipment.views.EquipmentTransfer()


def install():
    """Hook every equipment screen that exists. Raises ImportError without
    OpenWG.Gameface, RuntimeError if no screen could be hooked."""
    if _state['patches']:
        return
    try:
        from openwg_gameface import gf_mod_inject
    except ImportError:
        raise ImportError('OpenWG.Gameface (net.openwg.gameface_*.wotmod) is not installed; '
                          'the tank setup button needs it')
    import importlib
    view_class = make_view_class(gf_mod_inject)
    for module_name, class_name, method, section_name in HOOK_TARGETS:
        try:
            owner = getattr(importlib.import_module(module_name), class_name)
            section_class = globals()[section_name]
            _state['patches'].append(_hook(owner, method, view_class, section_class))
            _logger.info('equipment button hooked into %s.%s', class_name, method)
        except Exception:
            _logger.exception('could not hook %s.%s', class_name, method)
    if not _state['patches']:
        raise RuntimeError('no equipment screen found to add the button to')
    _logger.info('tank setup button installed (layout id %r)', layout_id())


def uninstall():
    while _state['patches']:
        owner, method, had_own, original = _state['patches'].pop()
        if had_own:
            setattr(owner, method, getattr(original, '__func__', original))
        else:
            delattr(owner, method)


def _hook(owner, method, view_class, section_class):
    """Wrap owner.method: after it ran, add our child view to the instance."""
    had_own = method in owner.__dict__
    original = getattr(owner, method)

    def wrapper(self, *args, **kwargs):
        result = original(self, *args, **kwargs)
        try:
            attach_child(self, layout_id(), view_class(section_class(self)))
        except Exception:
            _logger.exception('could not add the equipment button to %s', type(self).__name__)
        return result

    setattr(owner, method, wrapper)
    return (owner, method, had_own, original)


def attach_child(parent, position_id, view):
    """Add our view to a game view so that it becomes a sub view of the page.

    A ViewComponent (the hangar presenters) does not hold children itself: it
    registers them (_registerChild), prepares them with its own children and
    then sets them on the page's root view. A plain view that is the root of
    its window (the old tank setup screen) takes them with setChildView.
    """
    if hasattr(parent, '_registerChild'):
        parent._registerChild(position_id, view)
        how = 'registered as child component'
    else:
        parent.setChildView(position_id, view)
        how = 'set as child view'
    _logger.info('equipment button %s of %s', how, type(parent).__name__)


def make_view_class(gf_mod_inject):
    """Build the model and view classes (they derive from game classes, so
    they can only be created inside the client)."""
    import BigWorld
    from frameworks.wulf import ViewModel
    from gui.impl.pub.view_component import ViewComponent

    class EquipmentTransferModel(ViewModel):

        # 2 own properties + 1 for the ModInjectModel that gf_mod_inject adds.
        def __init__(self, properties=3, commands=2):
            super(EquipmentTransferModel, self).__init__(properties=properties, commands=commands)

        def _initialize(self):
            super(EquipmentTransferModel, self)._initialize()
            self._addStringProperty('sources', '{}')
            self._addBoolProperty('busy', False)
            self.onTake = self._addCommand('onTake')
            self.onLog = self._addCommand('onLog')
            gf_mod_inject(self, FEATURE, styles=STYLES, modules=MODULES)

        def setSources(self, value):
            self._setString(0, value)

        def setBusy(self, value):
            self._setBool(1, value)

    class EquipmentTransferView(ViewComponent):

        def __init__(self, section):
            super(EquipmentTransferView, self).__init__(layoutID=layout_id(),
                                                        model=EquipmentTransferModel)
            self._controller = TakeController(section, self.getViewModel(), BigWorld.callback)

        def _onLoading(self, *args, **kwargs):
            super(EquipmentTransferView, self)._onLoading(*args, **kwargs)
            _logger.info('equipment button view loaded')
            self._controller.refresh(report=True)

        def _finalize(self):
            self._controller.close()
            super(EquipmentTransferView, self)._finalize()

        def _getEvents(self):
            model = self.getViewModel()
            return ((model.onTake, self._controller.on_take),
                    (model.onLog, self._controller.on_page_log),
                    (game.items_cache().onSyncCompleted, self._controller.on_sync))

    return EquipmentTransferView


# --- The open equipment list, on either screen ---------------------------------

def _reference(obj):
    """A weak reference if the object allows one (the game's view classes use
    __slots__), else a plain one; the controller is closed with the view."""
    try:
        return weakref.ref(obj)
    except TypeError:
        return lambda: obj


class PresenterSection(object):
    """The equipment list of the hangar loadout (EquipmentsPresenter)."""

    def __init__(self, presenter):
        self._presenter = _reference(presenter)

    def _interactor(self):
        presenter = self._presenter()
        return presenter._interactor if presenter is not None else None

    def is_open(self):
        interactor = self._interactor()
        if interactor is None:
            return False
        try:
            from helpers import dependency
            from skeletons.gui.game_control import ILoadoutController
            return dependency.instance(ILoadoutController).interactor is interactor
        except Exception:
            return True

    def slot(self):
        return self._presenter()._currentSlotIndex

    def layout(self):
        return self._interactor().getCurrentLayout()

    def vehicle(self):
        return self._interactor().getItem()

    def select(self, slot, int_cd):
        self._presenter()._selectItem(slot, int_cd)


class OldScreenSection(object):
    """The equipment section of the older tank setup screen
    (HangarAmmunitionSetupView -> tankSetup -> OptDeviceSetupSubView)."""

    def __init__(self, setup_view):
        self._setup_view = _reference(setup_view)

    def _sub_view(self):
        setup_view = self._setup_view()
        tank_setup = getattr(setup_view, 'tankSetup', None) if setup_view is not None else None
        if tank_setup is None or tank_setup.getSelectedSetup() != OPT_DEVICES:
            return None
        return tank_setup.getCurrentSubView()

    def is_open(self):
        return self._sub_view() is not None

    def slot(self):
        return self._sub_view()._curSlotID

    def layout(self):
        return self._sub_view().getInteractor().getCurrentLayout()

    def vehicle(self):
        return self._sub_view().getInteractor().getItem()

    def select(self, slot, int_cd):
        self._sub_view()._selectItem(slot, int_cd)


# --- What happens behind the button -------------------------------------------

class TakeController(object):
    """Fills the model and handles onTake. The open equipment list is reached
    through `section` (PresenterSection / OldScreenSection), the game through
    `services` (game.py by default), so tests can stand in for both."""

    def __init__(self, section, model, call_later, services=game):
        self._section = section
        self._model = model
        self._call_later = call_later
        self._services = services
        self._alive = True
        self._busy = False
        self._refresh_pending = False

    def close(self):
        self._alive = False

    # --- data for the page ----------------------------------------------

    def refresh(self, report=False):
        self._refresh_pending = False
        if not self._alive:
            return
        target = self._services.garage_vehicle()
        if target is None:
            if report:
                _logger.info('button data: no garage vehicle yet')
            return
        groups = self._services.scan_all(target)
        self._model.setSources(ui_data.payload_json(groups))
        (_logger.info if report else _logger.debug)(
            'button data: %d device type(s) on other tanks', len(groups))

    def on_sync(self, *_):
        if self._alive and not self._refresh_pending:
            self._refresh_pending = True
            self._call_later(REFRESH_DELAY, self.refresh)

    def on_page_log(self, args=None):
        _logger.info('[page] %s', (args or {}).get('text', ''))

    # --- taking a device -------------------------------------------------

    def on_take(self, args=None):
        try:
            self._take(args or {})
        except Exception:
            _logger.exception('taking a device failed')
            self._message('Wotic: taking the device failed (details in game.log).', error=True)
            self._set_busy(False)

    def _take(self, args):
        if self._busy:
            return
        device_cd = int(args.get('intCD'))
        vehicle_inv_id = int(args.get('vehicleInvID'))
        _logger.info('take device %d from tank %d requested', device_cd, vehicle_inv_id)
        if not self._section.is_open():
            self._message('Wotic: open the equipment list first.', error=True)
            return
        slot = self._section.slot()
        if slot is None or slot < 0 or self._section.layout()[slot] is not None:
            self._message('Wotic: select an empty equipment slot first.', error=True)
            return
        item = self._services.device_item(device_cd)
        if item is None or not game_read.fits_slot(item, self._section.vehicle(), slot):
            self._message('Wotic: that device does not fit this slot.', error=True)
            return
        target = self._services.garage_vehicle()
        source = ui_data.find_source(self._services.scan_all(target), device_cd, vehicle_inv_id)
        if source is None or not source.available:
            self._message('Wotic: the device cannot be taken from that tank right now.',
                          error=True)
            self.refresh()
            return
        self._set_busy(True)
        self._services.start_transfer(source, target.invID, slot, install=False,
                                      on_finished=partial(self._on_demounted, source, slot))

    def _on_demounted(self, source, slot, report):
        if not report.succeeded:
            self._set_busy(False)
            self._message('Wotic: could not take %s from %s.'
                          % (source.device_name, source.vehicle_name), error=True)
            return
        self._services.when_in_depot(source.device_cd, partial(self._on_in_depot, source, slot))

    def _on_in_depot(self, source, slot, in_depot):
        # Let the equipment list handle the same item cache sync first.
        self._call_later(0.0, partial(self._select, source, slot, in_depot))

    def _select(self, source, slot, in_depot):
        self._set_busy(False)
        usable = (in_depot and self._alive and self._section.is_open()
                  and self._section.slot() == slot and self._section.layout()[slot] is None)
        if not usable:
            _logger.info('not selected into slot %s (in depot: %s, list open: %s, slot now: %s)',
                         slot, in_depot, self._alive and self._section.is_open(),
                         self._current_slot())
            self._message('Wotic: %s from %s is now in your depot.'
                          % (source.device_name, source.vehicle_name))
            return
        self._section.select(slot, source.device_cd)
        _logger.info('device %d selected into slot %d', source.device_cd, slot)
        self._message('Wotic: %s taken from %s. Press Apply to install it.'
                      % (source.device_name, source.vehicle_name))

    # --- helpers ------------------------------------------------------------

    def _current_slot(self):
        """The open slot, or None if the list is gone (for log lines only)."""
        try:
            return self._section.slot() if self._alive and self._section.is_open() else None
        except Exception:
            return None

    def _set_busy(self, value):
        self._busy = value
        if self._alive:
            self._model.setBusy(value)

    def _message(self, text, error=False):
        _logger.info('message to player: %s', text)
        self._services.push_message(text, error=error)
