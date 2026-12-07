# -*- coding: utf-8 -*-
"""The entry point loads the way the client's mod loader loads it."""
from __future__ import absolute_import, division, print_function

import importlib
import sys
import unittest

from tests.mods import fake_client, gamestubs


class EntryPointTest(unittest.TestCase):

    def setUp(self):
        self.input_handler = fake_client.input_handler()
        self.view_class = fake_client.make_member_change_view_class()
        self.original_filters = self.view_class.__dict__['_getDefaultFilters']
        self.presenter_class = fake_client.make_equipments_presenter_class()
        self.setup_view_class = fake_client.make_ammunition_setup_view_class()
        self.fakes = fake_client.setup_ui_modules(self.presenter_class, self.setup_view_class,
                                                  [], fake_client.FakeBigWorld())
        self.fakes.update({
            'gui.InputHandler': self.input_handler,
            'gui.impl.lobby.crew.member_change_view':
                fake_client.member_change_view_module(self.view_class),
        })

    def test_client_loader_imports_and_initialises_the_mod(self):
        with gamestubs.game_modules('equipment', self.fakes):
            package = importlib.import_module('gui.wotic_equipment')
            loader = gamestubs.SimulatedModLoader('equipment')
            with gamestubs.captured_log(package.LOGGER_NAME) as messages:
                modules = loader.load()
                hotkeys_after_init = list(self.input_handler.g_instance.onKeyDown.handlers)
                patched_after_init = self.view_class.__dict__['_getDefaultFilters']
                setup_hooked = ('_onLoading' in self.setup_view_class.__dict__
                                and '_initChildren' in self.presenter_class.__dict__)
                loader.unload()

        self.assertEqual([m.__name__ for m in modules], ['gui.mods.mod_wotic_equipment'])
        expected = '%s %s' % (package.MOD_ID, package.__version__)
        self.assertEqual(messages[0], expected + ' loaded')
        self.assertEqual(messages[-1], expected + ' unloaded')
        self.assertIn('tank setup button installed (layout id %d)' % fake_client.LAYOUT_ID,
                      messages)
        self.assertEqual([m for m in messages if 'could not' in m], [])
        self.assertEqual(len(hotkeys_after_init), 1)
        self.assertIsNot(patched_after_init, self.original_filters)
        self.assertTrue(setup_hooked)
        # fini() removed everything again.
        self.assertEqual(self.input_handler.g_instance.onKeyDown.handlers, [])
        self.assertIs(self.view_class.__dict__['_getDefaultFilters'], self.original_filters)
        self.assertNotIn('_onLoading', self.setup_view_class.__dict__)
        self.assertNotIn('_initChildren', self.presenter_class.__dict__)
        # The fake game packages are gone again.
        self.assertNotIn('gui', sys.modules)
        self.assertNotIn('gui.mods.mod_wotic_equipment', sys.modules)

    def test_one_failing_part_does_not_stop_the_others(self):
        # No crew window module at all, as if a game patch had moved it.
        del self.fakes['gui.impl.lobby.crew.member_change_view']
        with gamestubs.game_modules('equipment', self.fakes):
            package = importlib.import_module('gui.wotic_equipment')
            loader = gamestubs.SimulatedModLoader('equipment')
            with gamestubs.captured_log(package.LOGGER_NAME) as messages:
                loader.load()
                hotkeys_after_init = list(self.input_handler.g_instance.onKeyDown.handlers)
                loader.unload()
        self.assertIn('could not install the crew role filter', messages)
        self.assertEqual(len(hotkeys_after_init), 1)
        self.assertTrue(messages[0].endswith(' loaded'))
        self.assertTrue(messages[-1].endswith(' unloaded'))


if __name__ == '__main__':
    unittest.main()
