# -*- coding: utf-8 -*-
"""Tests of the equipment/crew slot data model (wotic_equipment.slots)."""
from __future__ import absolute_import, division, print_function

import unittest

from tests.mods import gamestubs

slots = gamestubs.import_source('equipment', 'wotic_equipment.slots')
Slot, VehicleSlots = slots.Slot, slots.VehicleSlots
EQUIPMENT, CREW = slots.EQUIPMENT, slots.CREW


def _example_vehicle():
    return VehicleSlots('example-vehicle', [
        Slot(CREW, 1, category='gunner', item=11),
        Slot(EQUIPMENT, 2, category='mobility'),
        Slot(EQUIPMENT, 0, category='firepower', item=101),
        Slot(CREW, 0, category='commander', item=10),
        Slot(EQUIPMENT, 1, item=102),
        Slot(CREW, 2, category='driver'),
    ])


class SlotTest(unittest.TestCase):

    def test_slot_without_item_is_empty(self):
        self.assertTrue(Slot(EQUIPMENT, 0).is_empty)
        self.assertFalse(Slot(EQUIPMENT, 0, item=101).is_empty)

    def test_rejects_unknown_kind_and_bad_index(self):
        self.assertRaises(ValueError, Slot, 'turret', 0)
        self.assertRaises(ValueError, Slot, EQUIPMENT, -1)
        self.assertRaises(ValueError, Slot, EQUIPMENT, 1.5)
        self.assertRaises(ValueError, Slot, EQUIPMENT, True)

    def test_equality_compares_all_fields(self):
        self.assertEqual(Slot(CREW, 0, 'commander', 10), Slot(CREW, 0, 'commander', 10))
        self.assertNotEqual(Slot(CREW, 0, 'commander', 10), Slot(CREW, 0, 'commander', 12))
        self.assertNotEqual(Slot(CREW, 0), Slot(EQUIPMENT, 0))


class VehicleSlotsTest(unittest.TestCase):

    def test_slots_are_ordered_by_kind_then_index(self):
        order = [(s.kind, s.index) for s in _example_vehicle().slots]
        self.assertEqual(order, [(EQUIPMENT, 0), (EQUIPMENT, 1), (EQUIPMENT, 2),
                                 (CREW, 0), (CREW, 1), (CREW, 2)])

    def test_of_kind_returns_only_that_kind(self):
        crew = _example_vehicle().of_kind(CREW)
        self.assertEqual([s.category for s in crew], ['commander', 'gunner', 'driver'])

    def test_empty_slots(self):
        vehicle = _example_vehicle()
        self.assertEqual(vehicle.empty_slots(EQUIPMENT), (Slot(EQUIPMENT, 2, 'mobility'),))
        self.assertEqual(len(vehicle.empty_slots()), 2)

    def test_fill_count(self):
        vehicle = _example_vehicle()
        self.assertEqual(vehicle.fill_count(EQUIPMENT), (2, 3))
        self.assertEqual(vehicle.fill_count(CREW), (2, 3))

    def test_vehicle_without_slots(self):
        vehicle = VehicleSlots('empty', [])
        self.assertEqual(vehicle.fill_count(EQUIPMENT), (0, 0))
        self.assertEqual(vehicle.empty_slots(), ())

    def test_rejects_duplicate_slots(self):
        self.assertRaises(ValueError, VehicleSlots, 'v', [Slot(CREW, 0), Slot(CREW, 0)])

    def test_rejects_unknown_kind_and_non_slots(self):
        self.assertRaises(ValueError, _example_vehicle().of_kind, 'turret')
        self.assertRaises(TypeError, VehicleSlots, 'v', [('crew', 0)])


if __name__ == '__main__':
    unittest.main()
