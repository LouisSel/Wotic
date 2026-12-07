# -*- coding: utf-8 -*-
"""Tests of the equipment button (wotic_equipment.setup_ui) with stand-ins.

TakeController is tested against a stand-in for the open equipment list and
for game.py; the section adapters against stand-ins of the two game screens;
the hooks against stand-ins for the client modules. None of this proves the
real client accepts it: that needs the in-game test.
"""
from __future__ import absolute_import, division, print_function

import importlib
import json
import unittest

from tests.mods import fake_client, gamestubs

t = gamestubs.import_source('equipment', 'wotic_equipment.transfer')
setup_ui = gamestubs.import_source('equipment', 'wotic_equipment.setup_ui')

VENTS = 102
TARGET_INV = 1


class FakeDevice(object):
    def __init__(self, fits=True):
        self._fits = fits

    def mayInstall(self, vehicle, slot):
        return (self._fits, '' if self._fits else 'does not fit')


class FakeSection(object):
    """Stands in for PresenterSection / OldScreenSection."""

    def __init__(self, slot=2, layout=None, is_open=True):
        self.current_slot = slot
        self.current_layout = layout if layout is not None else [11, 12, None]
        self.open = is_open
        self.selected = []

    def is_open(self):
        return self.open

    def slot(self):
        return self.current_slot

    def layout(self):
        return self.current_layout

    def vehicle(self):
        return 'copy-vehicle'

    def select(self, slot, int_cd):
        self.selected.append((slot, int_cd))
        self.current_layout[slot] = int_cd


class FakeTarget(object):
    invID = TARGET_INV


class FakeModel(object):
    def __init__(self):
        self.sources = None
        self.busy = []

    def setSources(self, value):
        self.sources = value

    def setBusy(self, value):
        self.busy.append(value)


class FakeServices(object):
    """Stands in for game.py."""

    def __init__(self, groups, device=None):
        self.groups = groups
        self.device = device or FakeDevice()
        self.messages = []
        self.transfers = []
        self.depot_waits = []

    def garage_vehicle(self):
        return FakeTarget()

    def scan_all(self, target):
        return self.groups

    def device_item(self, int_cd):
        return self.device

    def start_transfer(self, source, target_inv_id, slot, on_finished=None, install=True):
        self.transfers.append((source, target_inv_id, slot, install, on_finished))

    def when_in_depot(self, int_cd, then):
        self.depot_waits.append((int_cd, then))

    def push_message(self, text, error=False):
        self.messages.append((text, error))


def groups(blocked=None):
    source = t.EquipmentSource(5, 'Bravo', VENTS, 'Vents', 0, 2, 0, blocked, ())
    return [t.DeviceSources(VENTS, 'Vents', 0, (source,))]


class TakeControllerTest(unittest.TestCase):

    def make(self, blocked=None, device=None, **section_kwargs):
        self.section = FakeSection(**section_kwargs)
        self.model = FakeModel()
        self.later = []
        self.services = FakeServices(groups(blocked), device)
        return setup_ui.TakeController(self.section, self.model,
                                       lambda delay, fn: self.later.append((delay, fn)),
                                       services=self.services)

    def run_later(self):
        while self.later:
            self.later.pop(0)[1]()

    def test_refresh_sends_the_sources_as_json(self):
        controller = self.make()
        controller.refresh()
        data = json.loads(self.model.sources)
        self.assertEqual(data[str(VENTS)]['sources'][0]['tank'], 'Bravo')

    def test_syncs_are_coalesced(self):
        controller = self.make()
        controller.on_sync('reason', {})
        controller.on_sync('reason', {})
        self.assertEqual(len(self.later), 1)
        self.assertEqual(self.later[0][0], setup_ui.REFRESH_DELAY)
        self.run_later()
        self.assertIsNotNone(self.model.sources)

    def test_page_log_goes_to_game_log(self):
        controller = self.make()
        with gamestubs.captured_log('wotic.equipment') as messages:
            controller.on_page_log({'text': 'cards found: 3'})
        self.assertEqual(messages, ['[page] cards found: 3'])

    def test_take_demounts_then_selects_into_the_open_slot(self):
        controller = self.make()
        controller.on_take({'intCD': VENTS, 'vehicleInvID': 5})
        source, target_inv, slot, install, on_finished = self.services.transfers[0]
        self.assertEqual((source.vehicle_inv_id, target_inv, slot, install),
                         (5, TARGET_INV, 2, False))
        self.assertEqual(self.model.busy, [True])

        on_finished(t.TransferReport([(t.Demount(5, VENTS, 0, 2), t.DONE)]))
        int_cd, then = self.services.depot_waits[0]
        self.assertEqual(int_cd, VENTS)
        then(True)
        with gamestubs.captured_log('wotic.equipment') as messages:
            self.run_later()
        self.assertEqual(self.section.selected, [(2, VENTS)])
        self.assertEqual(self.model.busy, [True, False])
        self.assertIn('Press Apply', self.services.messages[-1][0])
        self.assertIn('device %d selected into slot 2' % VENTS, messages)

    def test_refuses_without_an_open_list_or_empty_slot(self):
        for kwargs in ({'layout': [11, 12, 13]}, {'is_open': False}, {'slot': None},
                       {'slot': -1}):
            controller = self.make(**kwargs)
            controller.on_take({'intCD': VENTS, 'vehicleInvID': 5})
            self.assertEqual(self.services.transfers, [], kwargs)
            self.assertTrue(self.services.messages[0][1], kwargs)

    def test_refuses_devices_that_do_not_fit_or_blocked_tanks(self):
        for kwargs in ({'device': FakeDevice(fits=False)}, {'blocked': t.IN_BATTLE}):
            controller = self.make(**kwargs)
            controller.on_take({'intCD': VENTS, 'vehicleInvID': 5})
            self.assertEqual(self.services.transfers, [], kwargs)
            self.assertTrue(self.services.messages[0][1], kwargs)

    def test_failed_demount_reports_and_frees_the_button(self):
        controller = self.make()
        controller.on_take({'intCD': VENTS, 'vehicleInvID': 5})
        on_finished = self.services.transfers[0][4]
        on_finished(t.TransferReport([(t.Demount(5, VENTS, 0, 2), t.FAILED)]))
        self.assertEqual(self.model.busy, [True, False])
        self.assertEqual(self.services.depot_waits, [])
        self.assertTrue(self.services.messages[-1][1])

    def test_list_closed_meanwhile_leaves_the_device_in_the_depot(self):
        controller = self.make()
        controller.on_take({'intCD': VENTS, 'vehicleInvID': 5})
        self.services.transfers[0][4](t.TransferReport([(t.Demount(5, VENTS, 0, 2), t.DONE)]))
        self.section.open = False
        self.services.depot_waits[0][1](True)
        with gamestubs.captured_log('wotic.equipment') as messages:
            self.run_later()
        self.assertEqual(self.section.selected, [])
        self.assertIn('now in your depot', self.services.messages[-1][0])
        self.assertTrue(any(m.startswith('not selected into slot 2') for m in messages))

    def test_list_destroyed_meanwhile_does_not_raise(self):
        controller = self.make()
        controller.on_take({'intCD': VENTS, 'vehicleInvID': 5})
        self.services.transfers[0][4](t.TransferReport([(t.Demount(5, VENTS, 0, 2), t.DONE)]))

        def gone():
            raise AttributeError("'NoneType' object has no attribute '_currentSlotIndex'")
        self.section.open = False
        self.section.slot = gone
        self.services.depot_waits[0][1](True)
        self.run_later()
        self.assertIn('now in your depot', self.services.messages[-1][0])

    def test_second_click_while_busy_is_ignored(self):
        controller = self.make()
        controller.on_take({'intCD': VENTS, 'vehicleInvID': 5})
        controller.on_take({'intCD': VENTS, 'vehicleInvID': 5})
        self.assertEqual(len(self.services.transfers), 1)


class FakeInteractor(object):
    def __init__(self, layout):
        self.layout = layout

    def getCurrentLayout(self):
        return self.layout

    def getItem(self):
        return 'copy-vehicle'


class FakePresenter(object):
    """The attributes PresenterSection uses on EquipmentsPresenter."""

    def __init__(self):
        self._interactor = FakeInteractor([None, 7, None])
        self._currentSlotIndex = 2
        self.selected = []

    def _selectItem(self, slot, int_cd):
        self.selected.append((slot, int_cd))


class SectionTest(unittest.TestCase):

    def test_presenter_section(self):
        presenter = FakePresenter()
        section = setup_ui.PresenterSection(presenter)
        self.assertTrue(section.is_open())  # loadout controller not reachable: assume open
        self.assertEqual(section.slot(), 2)
        self.assertEqual(section.layout(), [None, 7, None])
        self.assertEqual(section.vehicle(), 'copy-vehicle')
        section.select(2, VENTS)
        self.assertEqual(presenter.selected, [(2, VENTS)])
        presenter._interactor = None
        self.assertFalse(section.is_open())


class HookTest(unittest.TestCase):
    """setup_ui.install() against stand-ins for the client modules."""

    def setUp(self):
        self.presenter_class = fake_client.make_equipments_presenter_class()
        self.view_class = fake_client.make_ammunition_setup_view_class()
        self.inject_calls = []

    def fakes(self, presenter=True, old_screen=True, openwg=True):
        modules = fake_client.setup_ui_modules(
            self.presenter_class if presenter else None,
            self.view_class if old_screen else None,
            self.inject_calls, fake_client.FakeBigWorld())
        if not openwg:
            del modules['openwg_gameface']
        return modules

    def test_hangar_loadout_gets_the_child_view_and_page_files(self):
        with gamestubs.game_modules('equipment', self.fakes()):
            module = importlib.import_module('gui.wotic_equipment.setup_ui')
            module.install()
            presenter = self.presenter_class()
            with gamestubs.captured_log('wotic.equipment') as messages:
                presenter._initChildren()
            module.uninstall()
        self.assertTrue(presenter.children_inited)
        self.assertIn('equipment button registered as child component of EquipmentsPresenter',
                      messages)
        layout_id, child = presenter.children[0]
        self.assertEqual(layout_id, fake_client.LAYOUT_ID)
        model, name, styles, modules = self.inject_calls[0]
        self.assertIs(model, child.getViewModel())
        self.assertEqual(name, 'WoticEquipmentTransfer')
        self.assertEqual(styles, ['coui://gui/gameface/mods/wotic/equipment/EquipmentTransfer.css'])
        self.assertEqual(modules, ['coui://gui/gameface/mods/wotic/equipment/EquipmentTransfer.js'])
        self.assertEqual(model.names, ['sources', 'busy'])
        self.assertEqual(sorted(model.commands), ['onLog', 'onTake'])

    def test_old_screen_is_hooked_too(self):
        with gamestubs.game_modules('equipment', self.fakes()):
            module = importlib.import_module('gui.wotic_equipment.setup_ui')
            module.install()
            screen = self.view_class()
            screen._onLoading(selectedSection='optDevices')
            module.uninstall()
        self.assertEqual(screen.loaded_with, {'selectedSection': 'optDevices'})
        self.assertEqual(screen.children[0][0], fake_client.LAYOUT_ID)

    def test_uninstall_restores_the_inherited_methods(self):
        with gamestubs.game_modules('equipment', self.fakes()):
            module = importlib.import_module('gui.wotic_equipment.setup_ui')
            module.install()
            self.assertIn('_initChildren', self.presenter_class.__dict__)
            self.assertIn('_onLoading', self.view_class.__dict__)
            module.uninstall()
        self.assertNotIn('_initChildren', self.presenter_class.__dict__)
        self.assertNotIn('_onLoading', self.view_class.__dict__)

    def test_works_with_only_one_screen_present(self):
        with gamestubs.game_modules('equipment', self.fakes(old_screen=False)):
            module = importlib.import_module('gui.wotic_equipment.setup_ui')
            with gamestubs.captured_log('wotic.equipment') as messages:
                module.install()
            module.uninstall()
        self.assertTrue(any('hooked into EquipmentsPresenter' in m for m in messages))
        self.assertTrue(any('could not hook HangarAmmunitionSetupView' in m for m in messages))

    def test_fails_without_any_screen(self):
        with gamestubs.game_modules('equipment', self.fakes(presenter=False, old_screen=False)):
            module = importlib.import_module('gui.wotic_equipment.setup_ui')
            with gamestubs.captured_log('wotic.equipment') as messages:
                self.assertRaises(RuntimeError, module.install)
        self.assertEqual(len([m for m in messages if m.startswith('could not hook')]), 2)

    def test_needs_openwg_gameface(self):
        with gamestubs.game_modules('equipment', self.fakes(openwg=False)):
            module = importlib.import_module('gui.wotic_equipment.setup_ui')
            with self.assertRaises(ImportError) as raised:
                module.install()
        self.assertIn('OpenWG.Gameface', str(raised.exception))
        self.assertNotIn('_initChildren', self.presenter_class.__dict__)


if __name__ == '__main__':
    unittest.main()
