# -*- coding: utf-8 -*-
"""Tests of the equipment transfer logic (wotic_equipment.transfer)."""
from __future__ import absolute_import, division, print_function

import unittest

from tests.mods import gamestubs

t = gamestubs.import_source('equipment', 'wotic_equipment.transfer')

RAMMER, VENTS, OPTICS, PAID = 101, 102, 103, 104
DEVICES = {
    RAMMER: t.DeviceInfo(RAMMER, 'Gun Rammer', True, (), 0),
    VENTS: t.DeviceInfo(VENTS, 'Improved Ventilation', True, (), 0),
    OPTICS: t.DeviceInfo(OPTICS, 'Coated Optics', True, (), 2),
    PAID: t.DeviceInfo(PAID, 'Deluxe Thing', False, (('gold', 10),), 0),
}
TARGET = 1


def vehicle(inv_id, name, setups, active=0, state=t.AVAILABLE):
    return t.VehicleInfo(inv_id, name, state, active, setups)


def fits_all(int_cd):
    return True


def sources_by_device(groups):
    return dict((group.device_cd, group.sources) for group in groups)


class FindSourcesTest(unittest.TestCase):

    def test_lists_devices_of_other_tanks_and_skips_the_target(self):
        vehicles = [
            vehicle(TARGET, 'Target', {0: (RAMMER, None, None)}),
            vehicle(2, 'Bravo', {0: (VENTS, OPTICS, None)}),
        ]
        groups = t.find_sources(TARGET, vehicles, DEVICES, fits_all)
        self.assertEqual([g.device_name for g in groups], ['Coated Optics', 'Improved Ventilation'])
        vents = sources_by_device(groups)[VENTS][0]
        self.assertEqual((vents.vehicle_inv_id, vents.setup_index, vents.slot_index), (2, 0, 0))
        self.assertTrue(vents.available)
        self.assertTrue(vents.in_active_setup)

    def test_groups_carry_the_depot_count(self):
        groups = t.find_sources(TARGET, [vehicle(2, 'B', {0: (VENTS, OPTICS)})], DEVICES, fits_all)
        depot = dict((g.device_cd, g.in_depot) for g in groups)
        self.assertEqual(depot, {VENTS: 0, OPTICS: 2})

    def test_only_devices_that_fit_the_slot(self):
        vehicles = [vehicle(2, 'Bravo', {0: (VENTS, RAMMER, None)})]
        groups = t.find_sources(TARGET, vehicles, DEVICES, lambda cd: cd == RAMMER)
        self.assertEqual([g.device_cd for g in groups], [RAMMER])

    def test_compatibility_is_checked_once_per_device_type(self):
        calls = []

        def may_install(int_cd):
            calls.append(int_cd)
            return True
        vehicles = [vehicle(2, 'A', {0: (VENTS,)}), vehicle(3, 'B', {0: (VENTS,)})]
        t.find_sources(TARGET, vehicles, DEVICES, may_install)
        self.assertEqual(calls, [VENTS])

    def test_busy_or_damaged_tanks_are_listed_but_blocked(self):
        for state in (t.IN_BATTLE, t.IN_QUEUE, t.IN_PLATOON, t.LOCKED, t.NEEDS_REPAIR):
            groups = t.find_sources(TARGET, [vehicle(2, 'B', {0: (VENTS,)}, state=state)],
                                    DEVICES, fits_all)
            source = groups[0].sources[0]
            self.assertEqual(source.blocked_by, state)
            self.assertFalse(source.available)

    def test_paid_removal_is_listed_but_blocked_with_the_price(self):
        groups = t.find_sources(TARGET, [vehicle(2, 'B', {0: (PAID,)})], DEVICES, fits_all)
        source = groups[0].sources[0]
        self.assertEqual(source.blocked_by, t.REMOVAL_COSTS)
        self.assertEqual(source.removal_cost, (('gold', 10),))

    def test_tank_state_wins_over_removal_cost(self):
        groups = t.find_sources(TARGET, [vehicle(2, 'B', {0: (PAID,)}, state=t.IN_BATTLE)],
                                DEVICES, fits_all)
        self.assertEqual(groups[0].sources[0].blocked_by, t.IN_BATTLE)

    def test_inactive_setup_is_a_source(self):
        groups = t.find_sources(TARGET, [vehicle(2, 'B', {0: (None,), 1: (None, VENTS)})],
                                DEVICES, fits_all)
        source = groups[0].sources[0]
        self.assertEqual((source.setup_index, source.slot_index, source.active_setup), (1, 1, 0))
        self.assertFalse(source.in_active_setup)
        self.assertTrue(source.available)

    def test_device_in_two_setups_is_one_source_from_the_active_setup(self):
        groups = t.find_sources(TARGET, [vehicle(2, 'B', {0: (None, VENTS), 1: (VENTS,)},
                                                 active=1)], DEVICES, fits_all)
        sources = groups[0].sources
        self.assertEqual(len(sources), 1)
        self.assertEqual((sources[0].setup_index, sources[0].slot_index), (1, 0))

    def test_order_available_first_then_active_setup_then_name(self):
        vehicles = [
            vehicle(2, 'Zulu', {0: (VENTS,)}),
            vehicle(3, 'Alpha', {0: (VENTS,)}, state=t.IN_BATTLE),
            vehicle(4, 'Mike', {0: (None,), 1: (VENTS,)}),
            vehicle(5, 'bravo', {0: (VENTS,)}),
        ]
        sources = t.find_sources(TARGET, vehicles, DEVICES, fits_all)[0].sources
        self.assertEqual([s.vehicle_name for s in sources], ['bravo', 'Zulu', 'Mike', 'Alpha'])

    def test_rejects_unknown_states_and_missing_device_info(self):
        self.assertRaises(ValueError, t.find_sources, TARGET,
                          [vehicle(2, 'B', {0: (VENTS,)}, state='sleeping')], DEVICES, fits_all)
        self.assertRaises(ValueError, t.find_sources, TARGET,
                          [vehicle(2, 'B', {0: (999,)})], DEVICES, fits_all)

    def test_empty_garage(self):
        self.assertEqual(t.find_sources(TARGET, [], DEVICES, fits_all), [])


def make_source(setup_index=0, active_setup=0, blocked_by=None):
    return t.EquipmentSource(2, 'Bravo', VENTS, 'Improved Ventilation', setup_index, 3,
                             active_setup, blocked_by, ())


class PlanTransferTest(unittest.TestCase):

    def test_from_active_setup(self):
        self.assertEqual(t.plan_transfer(make_source(), TARGET, 1), (
            t.Demount(2, VENTS, 0, 3),
            t.Install(TARGET, VENTS, 1),
        ))

    def test_from_inactive_setup_switches_there_and_back(self):
        steps = t.plan_transfer(make_source(setup_index=1, active_setup=0), TARGET, 0)
        self.assertEqual(steps, (
            t.SwitchSetup(2, 1, False),
            t.Demount(2, VENTS, 1, 3),
            t.SwitchSetup(2, 0, True),
            t.Install(TARGET, VENTS, 0),
        ))
        self.assertEqual([s.cleanup for s in steps], [False, False, True, False])

    def test_without_install_stops_in_the_depot(self):
        steps = t.plan_transfer(make_source(setup_index=1, active_setup=0), TARGET, 0,
                                install=False)
        self.assertEqual(steps, (
            t.SwitchSetup(2, 1, False),
            t.Demount(2, VENTS, 1, 3),
            t.SwitchSetup(2, 0, True),
        ))

    def test_refuses_blocked_sources_same_tank_and_bad_slot(self):
        self.assertRaises(t.TransferError, t.plan_transfer,
                          make_source(blocked_by=t.REMOVAL_COSTS), TARGET, 0)
        self.assertRaises(t.TransferError, t.plan_transfer, make_source(), 2, 0)
        self.assertRaises(t.TransferError, t.plan_transfer, make_source(), TARGET, -1)


class TransferRunTest(unittest.TestCase):

    STEPS = (t.SwitchSetup(2, 1, False), t.Demount(2, VENTS, 1, 3),
             t.SwitchSetup(2, 0, True), t.Install(TARGET, VENTS, 0))

    def run_steps(self, outcomes):
        """Run STEPS; outcomes maps a step index to False to make it fail."""
        ran, reports = [], []

        def run_step(step, done):
            ran.append(step)
            done(outcomes.get(self.STEPS.index(step), True))
        run = t.TransferRun(self.STEPS, run_step, reports.append)
        run.start()
        self.assertTrue(run.finished)
        self.assertEqual(len(reports), 1)
        return ran, reports[0]

    def test_all_steps_succeed(self):
        ran, report = self.run_steps({})
        self.assertEqual(ran, list(self.STEPS))
        self.assertTrue(report.succeeded)
        self.assertIsNone(report.failed_step)

    def test_failure_skips_the_rest_but_still_switches_back(self):
        ran, report = self.run_steps({1: False})
        self.assertEqual(ran, [self.STEPS[0], self.STEPS[1], self.STEPS[2]])
        self.assertFalse(report.succeeded)
        self.assertEqual(report.failed_step, self.STEPS[1])
        self.assertEqual(report.status_of(t.Install), t.SKIPPED)
        self.assertEqual([status for _, status in report.results],
                         [t.DONE, t.FAILED, t.DONE, t.SKIPPED])

    def test_failed_switch_back_is_reported_but_install_still_runs(self):
        ran, report = self.run_steps({2: False})
        self.assertEqual(ran, list(self.STEPS))
        self.assertTrue(report.succeeded)
        self.assertEqual(report.failed_cleanups, (self.STEPS[2],))

    def test_asynchronous_steps(self):
        pending, reports = [], []
        run = t.TransferRun(self.STEPS[1:2], lambda step, done: pending.append(done),
                            reports.append)
        run.start()
        self.assertFalse(run.finished)
        pending[0](True)
        self.assertTrue(run.finished)
        self.assertTrue(reports[0].succeeded)

    def test_guards_against_misuse(self):
        pending = []
        run = t.TransferRun(self.STEPS[1:2], lambda step, done: pending.append(done),
                            lambda report: None)
        run.start()
        self.assertRaises(RuntimeError, run.start)
        pending[0](True)
        self.assertRaises(RuntimeError, pending[0], True)


if __name__ == '__main__':
    unittest.main()
