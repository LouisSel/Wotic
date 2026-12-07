# -*- coding: utf-8 -*-
"""Equipment transfer: find devices on other tanks for an empty slot, plan the move.

Plain logic on plain data, no game imports. game_read.py builds the inputs
from the client's objects; game.py carries out the planned steps with the
game's own actions and requests.

Rules (decided with the user on 2026-12-06):
- Sources are all other tanks in the garage, in any of their equipment
  setups, active or not.
- A tank that is in battle, in a queue or platoon, otherwise locked, or
  damaged is still listed, but blocked ("greyed out") with the reason.
- A device whose removal costs anything (gold, a demounting kit, ...) is
  listed but blocked, with the price. The mod never spends resources.
- One transfer fills one slot.

How a device leaves its tank, matching what a player can do by hand:
- Device in the tank's active setup: demount it from all setups.
- Device only in an inactive setup: switch the tank to that setup, demount,
  switch the tank back. The client can only demount from the active setup.
"""
from __future__ import absolute_import, division, print_function

from collections import namedtuple

# --- Why a source is blocked ---------------------------------------------

#: The tank can give up equipment.
AVAILABLE = 'available'
#: The tank is in a battle (or its battle has not ended for the server yet).
IN_BATTLE = 'in_battle'
#: The tank is waiting in a battle queue.
IN_QUEUE = 'in_queue'
#: The tank is selected in a platoon or other prebattle unit.
IN_PLATOON = 'in_platoon'
#: The tank is locked for another reason.
LOCKED = 'locked'
#: The tank is damaged; the game refuses to change its equipment until repaired.
NEEDS_REPAIR = 'needs_repair'
#: Removing the device would cost gold, a demounting kit or another resource.
REMOVAL_COSTS = 'removal_costs'

VEHICLE_STATES = (AVAILABLE, IN_BATTLE, IN_QUEUE, IN_PLATOON, LOCKED, NEEDS_REPAIR)


class TransferError(Exception):
    """A transfer was requested that the rules do not allow."""


# --- Input: what the garage looks like -----------------------------------

class DeviceInfo(namedtuple('DeviceInfo', 'int_cd name free_removal removal_cost in_depot')):
    """One kind of equipment (optional device).

    int_cd        the game's compact id of the device type
    name          display name
    free_removal  True if the player may demount it without paying
    removal_cost  ((currency, amount), ...) when not free, else ()
    in_depot      how many unused ones are in the depot (then no tank
                  needs to give one up: the game's tank setup installs it)
    """
    __slots__ = ()


class VehicleInfo(namedtuple('VehicleInfo', 'inv_id name state active_setup setups')):
    """One tank in the garage, as far as equipment transfer cares.

    inv_id        the game's inventory id of the vehicle
    name          display name
    state         one of VEHICLE_STATES
    active_setup  index of the active equipment setup
    setups        {setup index: (device int_cd or None per slot)}
    """
    __slots__ = ()


# --- Output: where a device can come from --------------------------------

class EquipmentSource(namedtuple('EquipmentSource', (
        'vehicle_inv_id', 'vehicle_name', 'device_cd', 'device_name',
        'setup_index', 'slot_index', 'active_setup', 'blocked_by', 'removal_cost'))):
    """One device on one other tank: a row of the short list.

    setup_index / slot_index  where the device sits on that tank. When it is
                              in several setups, the active one is used.
    active_setup              that tank's active setup (to switch back to)
    blocked_by                None if the transfer is possible, else the
                              reason: a VEHICLE_STATES value or REMOVAL_COSTS
    """
    __slots__ = ()

    @property
    def available(self):
        return self.blocked_by is None

    @property
    def in_active_setup(self):
        return self.setup_index == self.active_setup


class DeviceSources(namedtuple('DeviceSources', 'device_cd device_name in_depot sources')):
    """All other tanks that carry one kind of device, ordered for display.
    in_depot: unused ones in the depot (see DeviceInfo)."""
    __slots__ = ()

    @property
    def has_available(self):
        return any(source.available for source in self.sources)


def find_sources(target_inv_id, vehicles, devices, may_install):
    """Find devices on other tanks that fit one empty slot of the target.

    target_inv_id  inventory id of the tank being equipped (skipped as a source)
    vehicles       iterable of VehicleInfo
    devices        {int_cd: DeviceInfo} for every device on those vehicles
    may_install    function(int_cd) -> bool: does that device fit the slot?

    Returns a list of DeviceSources, sorted by device name. Within each, the
    sources come available first, then those in an active setup (fewer
    steps), then by tank name.
    """
    fits = {}
    found = {}
    for vehicle in vehicles:
        if vehicle.state not in VEHICLE_STATES:
            raise ValueError('unknown vehicle state %r for %r' % (vehicle.state, vehicle.name))
        if vehicle.inv_id == target_inv_id:
            continue
        for int_cd, setup_index, slot_index in _device_locations(vehicle):
            if int_cd not in fits:
                fits[int_cd] = bool(may_install(int_cd))
            if not fits[int_cd]:
                continue
            device = devices.get(int_cd)
            if device is None:
                raise ValueError('no DeviceInfo for device %r on %r' % (int_cd, vehicle.name))
            if vehicle.state != AVAILABLE:
                blocked_by = vehicle.state
            elif not device.free_removal:
                blocked_by = REMOVAL_COSTS
            else:
                blocked_by = None
            cost = () if device.free_removal else device.removal_cost
            found.setdefault(int_cd, []).append(EquipmentSource(
                vehicle.inv_id, vehicle.name, int_cd, device.name, setup_index, slot_index,
                vehicle.active_setup, blocked_by, cost))
    groups = [DeviceSources(int_cd, devices[int_cd].name, devices[int_cd].in_depot,
                            tuple(sorted(sources, key=_source_order)))
              for int_cd, sources in found.items()]
    return sorted(groups, key=lambda group: (group.device_name.lower(), group.device_cd))


def _device_locations(vehicle):
    """(int_cd, setup_index, slot_index) once per device on the vehicle.

    The same physical device can sit in several setups of one tank; it is
    reported once, preferring the active setup, then the lowest setup index.
    """
    order = [vehicle.active_setup] + sorted(i for i in vehicle.setups if i != vehicle.active_setup)
    seen = set()
    for setup_index in order:
        for slot_index, int_cd in enumerate(vehicle.setups.get(setup_index, ())):
            if int_cd and int_cd not in seen:
                seen.add(int_cd)
                yield int_cd, setup_index, slot_index


def _source_order(source):
    return (not source.available, not source.in_active_setup,
            source.vehicle_name.lower(), source.vehicle_inv_id)


# --- Plan: the requests that move one device -----------------------------

class SwitchSetup(namedtuple('SwitchSetup', 'vehicle_inv_id setup_index restore')):
    """Make another equipment setup of a tank the active one.

    restore=True marks the switch back to the original setup: it is a
    cleanup step and runs even if an earlier step failed.
    """
    __slots__ = ()

    @property
    def cleanup(self):
        return self.restore


class Demount(namedtuple('Demount', 'vehicle_inv_id device_cd setup_index slot_index')):
    """Demount a device from all setups of a tank into the depot. Only done
    when it is free.

    The client can only demount from the active setup: setup_index must be
    the tank's active setup when this step runs (a SwitchSetup before it
    takes care of that).
    """
    __slots__ = ()
    cleanup = False


class Install(namedtuple('Install', 'vehicle_inv_id device_cd slot_index')):
    """Install a device from the depot into a slot of the tank's active setup.
    Never buys: fails if the device is not in the depot."""
    __slots__ = ()
    cleanup = False


def plan_transfer(source, target_inv_id, target_slot, install=True):
    """The steps that move source's device into target_slot of the target tank.

    install=False stops once the device is in the depot: the tank setup
    screen then puts it into the slot itself (setup_ui.py).
    """
    if not source.available:
        raise TransferError('%s on %s cannot be taken: %s'
                            % (source.device_name, source.vehicle_name, source.blocked_by))
    if source.vehicle_inv_id == target_inv_id:
        raise TransferError('source and target are the same tank')
    if target_slot < 0:
        raise TransferError('invalid target slot %r' % (target_slot,))
    steps = []
    if not source.in_active_setup:
        steps.append(SwitchSetup(source.vehicle_inv_id, source.setup_index, False))
    steps.append(Demount(source.vehicle_inv_id, source.device_cd, source.setup_index,
                         source.slot_index))
    if not source.in_active_setup:
        steps.append(SwitchSetup(source.vehicle_inv_id, source.active_setup, True))
    if install:
        steps.append(Install(target_inv_id, source.device_cd, target_slot))
    return tuple(steps)


# --- Run: carry the steps out --------------------------------------------

DONE = 'done'
FAILED = 'failed'
SKIPPED = 'skipped'


class TransferReport(object):
    """What happened to each step of one transfer."""

    def __init__(self, results):
        #: ((step, DONE | FAILED | SKIPPED), ...) in plan order
        self.results = tuple(results)

    @property
    def succeeded(self):
        """True if every regular (non-cleanup) step was done."""
        return all(status == DONE for step, status in self.results if not step.cleanup)

    @property
    def failed_step(self):
        """The first regular step that failed, or None."""
        for step, status in self.results:
            if status == FAILED and not step.cleanup:
                return step
        return None

    @property
    def failed_cleanups(self):
        """Cleanup steps that failed (for example a tank left on the other setup)."""
        return tuple(step for step, status in self.results if step.cleanup and status == FAILED)

    def status_of(self, step_type):
        """Status of the first step of the given class, or None."""
        for step, status in self.results:
            if isinstance(step, step_type):
                return status
        return None


class TransferRun(object):
    """Runs planned steps one after another.

    run_step(step, done) starts one step and must call done(ok) exactly
    once, right away or later (the game's requests answer asynchronously).
    After a failed step the remaining regular steps are skipped, but cleanup
    steps still run. on_finished(TransferReport) is called once at the end.
    """

    def __init__(self, steps, run_step, on_finished):
        self._steps = tuple(steps)
        self._run_step = run_step
        self._on_finished = on_finished
        self._results = []
        self._next_index = 0
        self._failed = False
        self._started = False
        self._finished = False

    @property
    def finished(self):
        return self._finished

    def start(self):
        if self._started:
            raise RuntimeError('a TransferRun can only be started once')
        self._started = True
        self._advance()

    def _advance(self):
        while self._next_index < len(self._steps):
            step = self._steps[self._next_index]
            self._next_index += 1
            if self._failed and not step.cleanup:
                self._results.append((step, SKIPPED))
                continue
            self._run_step(step, self._done_callback(step))
            return
        self._finished = True
        self._on_finished(TransferReport(self._results))

    def _done_callback(self, step):
        state = {'called': False}

        def done(ok):
            if state['called']:
                raise RuntimeError('done() called twice for %r' % (step,))
            state['called'] = True
            self._results.append((step, DONE if ok else FAILED))
            if not ok and not step.cleanup:
                self._failed = True
            self._advance()
        return done
