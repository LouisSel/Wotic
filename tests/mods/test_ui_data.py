# -*- coding: utf-8 -*-
"""Tests of the data sent to the tank setup page (wotic_equipment.ui_data)."""
from __future__ import absolute_import, division, print_function

import json
import unittest

from tests.mods import gamestubs

t = gamestubs.import_source('equipment', 'wotic_equipment.transfer')
ui_data = gamestubs.import_source('equipment', 'wotic_equipment.ui_data')


def source(inv_id, tank, setup=0, active=0, blocked=None, cost=(), device_cd=102):
    return t.EquipmentSource(inv_id, tank, device_cd, 'Vents', setup, 2, active, blocked, cost)


GROUPS = [t.DeviceSources(102, 'Vents', 1, (
    source(5, 'Bravo'),
    source(6, 'Mike', setup=1, active=0),
    source(7, 'Busy', blocked=t.IN_BATTLE),
    source(8, 'Pricey', blocked=t.REMOVAL_COSTS, cost=(('gold', 10),)),
))]


class PayloadTest(unittest.TestCase):

    def test_entries_as_the_page_reads_them(self):
        entry = ui_data.payload(GROUPS)['102']
        self.assertEqual(entry['name'], 'Vents')
        self.assertEqual(entry['inDepot'], 1)
        self.assertEqual(entry['sources'][0], {'inv': 5, 'tank': 'Bravo', 'setup': 1, 'slot': 3,
                                               'switch': False, 'blocked': None})
        self.assertEqual(entry['sources'][1]['switch'], True)
        self.assertEqual(entry['sources'][1]['setup'], 2)
        self.assertEqual(entry['sources'][2]['blocked'], 'in battle')
        self.assertEqual(entry['sources'][3]['blocked'], 'removal costs 10 gold')

    def test_json_is_ascii_and_round_trips(self):
        groups = [t.DeviceSources(7, u'Bélier optics', 0, (source(1, u'Bélier', device_cd=7),))]
        text = ui_data.payload_json(groups)
        text.encode('ascii')  # raises if not ASCII
        self.assertEqual(json.loads(text)['7']['sources'][0]['tank'], u'Bélier')

    def test_find_source(self):
        self.assertEqual(ui_data.find_source(GROUPS, 102, 6).vehicle_name, 'Mike')
        self.assertIsNone(ui_data.find_source(GROUPS, 102, 99))
        self.assertIsNone(ui_data.find_source(GROUPS, 999, 5))


if __name__ == '__main__':
    unittest.main()
