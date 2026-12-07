# -*- coding: utf-8 -*-
"""Tests of the test-hotkey output (wotic_equipment.debug)."""
from __future__ import absolute_import, division, print_function

import unittest

from tests.mods import gamestubs

debug = gamestubs.import_source('equipment', 'wotic_equipment.debug')
t = gamestubs.import_source('equipment', 'wotic_equipment.transfer')


def source(inv_id, name, device_cd=102, setup=0, active=0, blocked=None, cost=()):
    return t.EquipmentSource(inv_id, name, device_cd, 'Vents', setup, 0, active, blocked, cost)


def scan_with(sources_per_slot, in_depot=0):
    return [(slot, [t.DeviceSources(102, 'Vents', in_depot, tuple(sources))])
            for slot, sources in sources_per_slot]


class OptionsTest(unittest.TestCase):

    def test_numbers_only_available_sources_up_to_nine(self):
        sources = [source(i, 'T%d' % i) for i in range(2, 14)]
        sources.insert(0, source(99, 'Busy', blocked=t.IN_BATTLE))
        options = debug.number_options(scan_with([(0, sources)]))
        self.assertEqual([o.number for o in options], list(range(1, 10)))
        self.assertNotIn(99, [o.source.vehicle_inv_id for o in options])

    def test_find_available_again_in_a_fresh_scan(self):
        options = debug.number_options(scan_with([(1, [source(2, 'Bravo')])]))
        key = options[0].key()
        self.assertEqual(key, (1, 2, 102))
        self.assertIsNotNone(debug.find_available(scan_with([(1, [source(2, 'Bravo')])]), key))
        now_busy = scan_with([(1, [source(2, 'Bravo', blocked=t.IN_BATTLE)])])
        self.assertIsNone(debug.find_available(now_busy, key))
        self.assertIsNone(debug.find_available(scan_with([(0, [source(2, 'Bravo')])]), key))


class FormatTest(unittest.TestCase):

    def test_describe(self):
        self.assertEqual(debug.describe(source(2, 'Bravo')),
                         'Vents <- Bravo (setup 1, slot 1): ready')
        self.assertIn('switches the tank to setup 2 and back',
                      debug.describe(source(2, 'Bravo', setup=1, active=0)))
        self.assertIn('blocked: in battle', debug.describe(source(2, 'B', blocked=t.IN_BATTLE)))
        self.assertIn('blocked: removal costs 10 gold',
                      debug.describe(source(2, 'B', blocked=t.REMOVAL_COSTS,
                                            cost=(('gold', 10),))))

    def test_format_scan(self):
        scan = scan_with([(2, [source(2, 'Bravo'), source(3, 'Busy', blocked=t.IN_QUEUE)])])
        lines = debug.format_scan('Target', scan, debug.number_options(scan))
        self.assertEqual(lines[0], 'Equipment sources for Target (active setup):')
        self.assertEqual(lines[1], '  empty slot 3:')
        self.assertTrue(lines[2].startswith('    [1] Vents <- Bravo'))
        self.assertTrue(lines[3].startswith('    [-] Vents <- Busy'))
        self.assertIn('Ctrl+Alt+Shift+<number>', lines[-1])

    def test_format_scan_points_to_the_depot(self):
        scan = scan_with([(0, [source(2, 'Bravo')])], in_depot=1)
        lines = debug.format_scan('Target', scan, debug.number_options(scan))
        self.assertIn('Vents: 1 in your depot', lines[2])
        self.assertTrue(lines[3].startswith('    [1] Vents <- Bravo'))

    def test_format_scan_without_empty_slots(self):
        self.assertEqual(debug.format_scan('T', [], [])[1], '  no empty equipment slot')

    def test_format_report(self):
        steps = t.plan_transfer(source(2, 'Bravo', setup=1, active=0), 1, 0)
        report = t.TransferReport([(steps[0], t.DONE), (steps[1], t.FAILED),
                                   (steps[2], t.FAILED), (steps[3], t.SKIPPED)])
        lines = debug.format_report(report)
        self.assertEqual(lines[0], 'Transfer FAILED.')
        self.assertIn('switch tank 2 to setup 2', lines[1])
        self.assertIn('switch it back by hand', lines[-1])


if __name__ == '__main__':
    unittest.main()
