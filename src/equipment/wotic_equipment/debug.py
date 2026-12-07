# -*- coding: utf-8 -*-
"""Text output and option numbering for the test hotkeys (until the UI exists).

Pure functions: game.py passes in the scan result and writes the lines to
game.log. Slot and setup numbers are shown from 1, as in the game.
"""
from __future__ import absolute_import, division, print_function

from collections import namedtuple

from .transfer import (IN_BATTLE, IN_PLATOON, IN_QUEUE, LOCKED, NEEDS_REPAIR,
                       REMOVAL_COSTS)

#: Most options that can be picked with the digit keys 1-9.
MAX_OPTIONS = 9

REASON_TEXT = {
    IN_BATTLE: 'in battle',
    IN_QUEUE: 'waiting in a battle queue',
    IN_PLATOON: 'in a platoon',
    LOCKED: 'locked',
    NEEDS_REPAIR: 'needs repair',
    REMOVAL_COSTS: 'removal costs',
}


class Option(namedtuple('Option', 'number target_slot source')):
    """An available source, numbered for the digit hotkeys."""
    __slots__ = ()

    def key(self):
        """Identity used to find the same option again in a fresh scan."""
        return (self.target_slot, self.source.vehicle_inv_id, self.source.device_cd)


def number_options(scan):
    """Number the available sources of a scan, 1..MAX_OPTIONS, in display order.

    scan: [(target_slot, [DeviceSources, ...]), ...] as game.scan() returns it.
    """
    options = []
    for target_slot, groups in scan:
        for group in groups:
            for source in group.sources:
                if source.available and len(options) < MAX_OPTIONS:
                    options.append(Option(len(options) + 1, target_slot, source))
    return options


def find_available(scan, key):
    """Find an option again in a fresh scan by its key(); None if it is gone or
    no longer available."""
    target_slot, vehicle_inv_id, device_cd = key
    for slot, groups in scan:
        if slot != target_slot:
            continue
        for group in groups:
            for source in group.sources:
                if (source.vehicle_inv_id == vehicle_inv_id and source.device_cd == device_cd
                        and source.available):
                    return Option(0, slot, source)
    return None


def format_cost(cost):
    return ', '.join('%s %s' % (amount, currency) for currency, amount in cost) or 'unknown'


def describe(source):
    """One line about one source: where it is and whether it can be taken."""
    where = '%s (setup %d, slot %d)' % (source.vehicle_name, source.setup_index + 1,
                                        source.slot_index + 1)
    if source.available:
        status = 'ready'
        if not source.in_active_setup:
            status += ', switches the tank to setup %d and back' % (source.setup_index + 1)
    elif source.blocked_by == REMOVAL_COSTS:
        status = 'blocked: removal costs %s' % format_cost(source.removal_cost)
    else:
        status = 'blocked: %s' % REASON_TEXT.get(source.blocked_by, source.blocked_by)
    return '%s <- %s: %s' % (source.device_name, where, status)


def format_scan(vehicle_name, scan, options):
    """The lines written to game.log for one scan."""
    numbers = dict((option.key(), option.number) for option in options)
    lines = ['Equipment sources for %s (active setup):' % vehicle_name]
    if not scan:
        lines.append('  no empty equipment slot')
    for target_slot, groups in scan:
        lines.append('  empty slot %d:' % (target_slot + 1))
        if not groups:
            lines.append('    no fitting device on another tank')
        for group in groups:
            if group.in_depot:
                lines.append('    (%s: %d in your depot - install it from the tank setup, '
                             'no tank needs to give one up)' % (group.device_name, group.in_depot))
            for source in group.sources:
                number = numbers.get((target_slot, source.vehicle_inv_id, source.device_cd))
                label = '[%d]' % number if number else '[-]'
                lines.append('    %s %s' % (label, describe(source)))
    if options:
        lines.append('Press Ctrl+Alt+Shift+<number> to move that device.')
    return lines


def format_report(report):
    """The lines written to game.log after a transfer."""
    lines = ['Transfer %s.' % ('finished' if report.succeeded else 'FAILED')]
    for step, status in report.results:
        lines.append('  %-7s %s' % (status, _describe_step(step)))
    if report.failed_cleanups:
        lines.append('  Note: a tank could not be switched back to its setup; '
                     'switch it back by hand.')
    return lines


def _describe_step(step):
    name = type(step).__name__
    if name == 'SwitchSetup':
        return 'switch tank %d to setup %d' % (step.vehicle_inv_id, step.setup_index + 1)
    if name == 'Demount':
        return 'demount device %d from tank %d, setup %d slot %d' % (
            step.device_cd, step.vehicle_inv_id, step.setup_index + 1, step.slot_index + 1)
    if name == 'Install':
        return 'install device %d on tank %d, slot %d' % (
            step.device_cd, step.vehicle_inv_id, step.slot_index + 1)
    return repr(step)
