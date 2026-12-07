# -*- coding: utf-8 -*-
"""Tests of reading game objects (wotic_equipment.game_read) with stand-ins.

The stand-ins are hand-written and mimic only the attributes game_read uses,
named as in client 2.4.2.1.
"""
from __future__ import absolute_import, division, print_function

import unittest

from tests.mods import gamestubs

game_read = gamestubs.import_source('equipment', 'wotic_equipment.game_read')
t = gamestubs.import_source('equipment', 'wotic_equipment.transfer')


class FakeMoney(object):
    def __init__(self, **values):
        self._values = values

    def getSetCurrencies(self):
        return [c for c in ('credits', 'gold', 'crystal') if self._values.get(c)]

    def get(self, currency, default=None):
        return self._values.get(currency, default)


class FakePrice(object):
    def __init__(self, money):
        self.price = money


class FakeDevice(object):
    def __init__(self, int_cd, name, removable=True, removal_gold=0, fits=True, in_depot=0):
        self.intCD = int_cd
        self.userName = name
        self.isRemovable = removable
        self.inventoryCount = in_depot
        self._removal_gold = removal_gold
        self._fits = fits
        self.install_checks = []

    def getRemovalPrice(self, proxy=None):
        return FakePrice(FakeMoney(gold=self._removal_gold) if self._removal_gold else FakeMoney())

    def mayInstall(self, vehicle, slotIdx=None):
        self.install_checks.append((vehicle, slotIdx))
        return (True, '') if self._fits else (False, 'not for this vehicle')


class FakeEquipment(object):
    """Like vehicle_equipment._Equipment: iterable, None for empty slots."""

    def __init__(self, items):
        self._items = list(items)

    def __iter__(self):
        return iter(self._items)

    def __getitem__(self, index):
        return self._items[index] if index < len(self._items) else None

    def getCapacity(self):
        return len(self._items)


class FakeSetupLayouts(object):
    def __init__(self, setups, layout_index):
        self._setups = dict((i, FakeEquipment(s)) for i, s in enumerate(setups))
        self.capacity = len(setups)
        self.layoutIndex = layout_index

    def setupByIndex(self, index):
        return self._setups.get(index)


class FakeOptDevices(object):
    def __init__(self, setups, layout_index):
        self.setupLayouts = FakeSetupLayouts(setups, layout_index)
        self.installed = self.setupLayouts.setupByIndex(layout_index)


class FakeVehicle(object):
    def __init__(self, inv_id, name, setups, layout_index=0, **flags):
        self.invID = inv_id
        self.shortUserName = name
        self.optDevices = FakeOptDevices(setups, layout_index)
        for flag in ('isInBattle', 'isDisabled', 'isAwaitingBattle', 'isInPrebattle',
                     'isLocked', 'isBroken'):
            setattr(self, flag, flags.get(flag, False))


class FakeWotPlus(object):
    def __init__(self, free_cds=()):
        self._free = set(free_cds)

    def isFreeToDemount(self, device):
        return device.intCD in self._free


class VehicleStateTest(unittest.TestCase):

    def test_states(self):
        cases = [
            ({}, t.AVAILABLE),
            ({'isInBattle': True, 'isLocked': True}, t.IN_BATTLE),
            ({'isDisabled': True, 'isLocked': True}, t.IN_BATTLE),
            ({'isAwaitingBattle': True, 'isLocked': True}, t.IN_QUEUE),
            ({'isInPrebattle': True, 'isLocked': True}, t.IN_PLATOON),
            ({'isLocked': True}, t.LOCKED),
            ({'isBroken': True}, t.NEEDS_REPAIR),
        ]
        for flags, expected in cases:
            self.assertEqual(game_read.vehicle_state(FakeVehicle(1, 'V', [[]], **flags)),
                             expected, flags)


class ReadTest(unittest.TestCase):

    def setUp(self):
        self.vents = FakeDevice(102, 'Improved Ventilation', in_depot=1)
        self.deluxe = FakeDevice(104, 'Deluxe Thing', removable=False, removal_gold=10)
        self.plus = FakeDevice(105, 'Plus Thing', removable=False, removal_gold=10)
        self.bravo = FakeVehicle(2, 'Bravo', [[self.vents, None, self.deluxe],
                                              [self.vents, self.plus, None]], layout_index=1)

    def test_read_vehicle_lists_every_setup(self):
        info = game_read.read_vehicle(self.bravo)
        self.assertEqual(info, t.VehicleInfo(2, 'Bravo', t.AVAILABLE, 1,
                                             {0: (102, None, 104), 1: (102, 105, None)}))

    def test_read_device_free_or_priced(self):
        wot_plus = FakeWotPlus(free_cds=[105])
        self.assertEqual(game_read.read_device(self.vents, None, wot_plus),
                         t.DeviceInfo(102, 'Improved Ventilation', True, (), 1))
        self.assertEqual(game_read.read_device(self.deluxe, None, wot_plus),
                         t.DeviceInfo(104, 'Deluxe Thing', False, (('gold', 10),), 0))
        self.assertEqual(game_read.read_device(self.plus, None, wot_plus),
                         t.DeviceInfo(105, 'Plus Thing', True, (), 0))

    def test_read_garage_reads_each_device_once(self):
        infos, devices, items = game_read.read_garage([self.bravo], None, FakeWotPlus())
        self.assertEqual([i.inv_id for i in infos], [2])
        self.assertEqual(sorted(devices), [102, 104, 105])
        self.assertIs(items[102], self.vents)

    def test_empty_slots_of_the_active_setup(self):
        self.assertEqual(game_read.empty_slots(self.bravo), [2])

    def test_fits_slot_asks_the_device(self):
        target = FakeVehicle(1, 'Target', [[None, None, None]])
        self.assertTrue(game_read.fits_slot(self.vents, target, 2))
        self.assertEqual(self.vents.install_checks, [(target, 2)])
        self.assertFalse(game_read.fits_slot(FakeDevice(9, 'X', fits=False), target, 0))

    def test_end_to_end_with_find_sources(self):
        target = FakeVehicle(1, 'Target', [[None, None, None]])
        infos, devices, items = game_read.read_garage([target, self.bravo], None,
                                                      FakeWotPlus())
        groups = t.find_sources(target.invID, infos, devices,
                                lambda cd: game_read.fits_slot(items[cd], target, 0))
        found = dict((g.device_cd, g.sources[0]) for g in groups)
        self.assertTrue(found[102].available)
        self.assertEqual(found[102].setup_index, 1)  # active setup preferred
        self.assertEqual(found[104].blocked_by, t.REMOVAL_COSTS)


if __name__ == '__main__':
    unittest.main()
