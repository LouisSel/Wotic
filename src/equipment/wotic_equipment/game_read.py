# -*- coding: utf-8 -*-
"""Read the client's vehicle and device objects into transfer.py's plain data.

The game objects are passed in; nothing here imports game modules, so the
tests can use simple stand-ins. The attribute names follow the client
(2.4.2.1): gui.shared.gui_items.Vehicle, artefacts.OptionalDevice and
vehicle_equipment (optDevices.installed / .setupLayouts).
"""
from __future__ import absolute_import, division, print_function

from .transfer import (AVAILABLE, IN_BATTLE, IN_PLATOON, IN_QUEUE, LOCKED, NEEDS_REPAIR,
                       DeviceInfo, VehicleInfo)


def vehicle_state(vehicle):
    """Why the vehicle cannot give up equipment right now, or AVAILABLE."""
    if vehicle.isInBattle or vehicle.isDisabled:
        return IN_BATTLE
    if vehicle.isAwaitingBattle:
        return IN_QUEUE
    if vehicle.isInPrebattle:
        return IN_PLATOON
    if vehicle.isLocked:
        return LOCKED
    if vehicle.isBroken:
        return NEEDS_REPAIR
    return AVAILABLE


def read_vehicle(vehicle):
    """VehicleInfo with every equipment setup of the vehicle."""
    layouts = vehicle.optDevices.setupLayouts
    setups = {}
    for setup_index in range(layouts.capacity):
        setup = layouts.setupByIndex(setup_index)
        setups[setup_index] = tuple(item.intCD if item is not None else None
                                    for item in (setup if setup is not None else ()))
    return VehicleInfo(vehicle.invID, vehicle.shortUserName, vehicle_state(vehicle),
                       layouts.layoutIndex, setups)


def read_device(item, items_proxy, wot_plus):
    """DeviceInfo for one optional device.

    Free means what the game's own demount action treats as free: the device
    is removable, or WoT Plus lets this player demount it for free.
    """
    free = bool(item.isRemovable or wot_plus.isFreeToDemount(item))
    cost = ()
    if not free:
        price = item.getRemovalPrice(items_proxy).price
        cost = tuple((currency, price.get(currency)) for currency in price.getSetCurrencies())
    return DeviceInfo(item.intCD, item.userName, free, cost, item.inventoryCount or 0)


def read_garage(vehicles, items_proxy, wot_plus):
    """Read all vehicles and the devices on them.

    Returns (vehicle infos, {int_cd: DeviceInfo}, {int_cd: device item}).
    The device items are kept for compatibility checks (mayInstall).
    """
    infos = []
    devices = {}
    items = {}
    for vehicle in vehicles:
        infos.append(read_vehicle(vehicle))
        layouts = vehicle.optDevices.setupLayouts
        for setup_index in range(layouts.capacity):
            for item in layouts.setupByIndex(setup_index) or ():
                if item is not None and item.intCD not in devices:
                    devices[item.intCD] = read_device(item, items_proxy, wot_plus)
                    items[item.intCD] = item
    return infos, devices, items


def empty_slots(vehicle):
    """Indexes of the empty equipment slots in the vehicle's active setup."""
    installed = vehicle.optDevices.installed
    return [index for index in range(installed.getCapacity()) if installed[index] is None]


def fits_slot(item, vehicle, slot_index):
    """True if the device may be installed in that slot of the vehicle."""
    ok, _reason = item.mayInstall(vehicle, slot_index)
    return bool(ok)
