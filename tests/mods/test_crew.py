# -*- coding: utf-8 -*-
"""Tests of the crew part: opening the game's crew-member window, filtered."""
from __future__ import absolute_import, division, print_function

import importlib
import unittest

from tests.mods import fake_client, gamestubs

crew = gamestubs.import_source('equipment', 'wotic_equipment.crew')


class HelpersTest(unittest.TestCase):

    def test_empty_seats(self):
        self.assertEqual(crew.empty_seats([(0, 'cmd'), (2, None), (1, None)]), [1, 2])
        self.assertEqual(crew.empty_seats([(0, 'cmd')]), [])

    def test_location_filter_keeps_other_windows_and_does_not_mutate(self):
        stored = {'barracks': {'location': ['in_barracks']},
                  'memberChange': {'location': ['in_barracks', 'dismissed']}}
        result = crew.with_location_in_tank(stored)
        self.assertEqual(result['memberChange'], {'location': ['in_tank']})
        self.assertEqual(result['barracks'], {'location': ['in_barracks']})
        self.assertEqual(stored['memberChange'], {'location': ['in_barracks', 'dismissed']})
        self.assertEqual(crew.with_location_in_tank(None),
                         {'memberChange': {'location': ['in_tank']}})

    def test_role_filter(self):
        self.assertEqual(crew.with_role({'vehicleType': 'heavyTank'}, 'loader'),
                         {'vehicleType': 'heavyTank', 'tankmanRole': 'loader'})


class CrewWindowTest(unittest.TestCase):
    """game.open_crew_change and the role filter, against stand-ins."""

    def setUp(self):
        self.view_class = fake_client.make_member_change_view_class()
        self.settings = fake_client.FakeAccountSettings({'tankmenList': {'other': {'x': [1]}}})
        self.bigworld = fake_client.FakeBigWorld()
        self.opened = []

        def show(slot_index, vehicle_inv_id):
            # The real call opens the window, which builds its filters.
            self.opened.append((slot_index, vehicle_inv_id, self.view_class('gunner')))

        self.fakes = {
            'gui.impl.lobby.crew.member_change_view':
                fake_client.member_change_view_module(self.view_class),
            'account_helpers.AccountSettings':
                fake_client.account_settings_module(self.settings),
            'gui.shared.event_dispatcher': fake_client.event_dispatcher_module(show),
            'BigWorld': fake_client.bigworld_module(self.bigworld),
        }

    def test_window_opened_by_the_mod_is_filtered(self):
        with gamestubs.game_modules('equipment', self.fakes):
            game = importlib.import_module('gui.wotic_equipment.game')
            game.install_crew_role_filter()
            game.open_crew_change(7, 2)
            normal = self.view_class('driver')
            game.uninstall_crew_role_filter()

        slot, vehicle, window = self.opened[0]
        self.assertEqual((slot, vehicle), (2, 7))
        self.assertEqual(window.filters, {'tankmanRole': 'gunner'})
        self.assertEqual(self.settings.store['tankmenList'],
                         {'other': {'x': [1]}, 'memberChange': {'location': ['in_tank']}})
        self.assertEqual(normal.filters, {})  # windows opened by the game: untouched
        self.assertEqual(self.bigworld.callbacks[0][0], game.ROLE_FILTER_TIMEOUT)

    def test_role_filter_follows_seat_changes_in_that_window(self):
        with gamestubs.game_modules('equipment', self.fakes):
            game = importlib.import_module('gui.wotic_equipment.game')
            game.install_crew_role_filter()
            game.open_crew_change(7, 2)
            window = self.opened[0][2]
            window.select_seat('loader')
            game.uninstall_crew_role_filter()
        self.assertEqual(window.filters, {'tankmanRole': 'loader'})

    def test_uninstall_restores_the_game_method(self):
        original = self.view_class.__dict__['_getDefaultFilters']
        with gamestubs.game_modules('equipment', self.fakes):
            game = importlib.import_module('gui.wotic_equipment.game')
            game.install_crew_role_filter()
            self.assertIsNot(self.view_class.__dict__['_getDefaultFilters'], original)
            game.uninstall_crew_role_filter()
        self.assertIs(self.view_class.__dict__['_getDefaultFilters'], original)

    def test_errors_in_the_role_filter_fall_back_to_the_game_filters(self):
        # A window class without __dict__: marking the instance fails.
        SlottedView = fake_client.make_member_change_view_class(slotted=True)
        self.fakes['gui.impl.lobby.crew.member_change_view'] = \
            fake_client.member_change_view_module(SlottedView)
        with gamestubs.game_modules('equipment', self.fakes):
            game = importlib.import_module('gui.wotic_equipment.game')
            game.install_crew_role_filter()
            game._state['crew_role_pending'] = True
            with gamestubs.captured_log('wotic.equipment') as messages:
                window = SlottedView('gunner', {'vehicleType': 'mediumTank'})
            game.uninstall_crew_role_filter()
        self.assertEqual(window.filters, {'vehicleType': 'mediumTank'})
        self.assertTrue(any('role filter failed' in m for m in messages))

    def test_opens_without_role_filter_when_the_patch_is_missing(self):
        with gamestubs.game_modules('equipment', self.fakes):
            game = importlib.import_module('gui.wotic_equipment.game')
            game.open_crew_change(7, 2)
        self.assertEqual(self.opened[0][2].filters, {})
        self.assertEqual(self.settings.store['tankmenList']['memberChange'],
                         {'location': ['in_tank']})


if __name__ == '__main__':
    unittest.main()
