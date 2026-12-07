# -*- coding: utf-8 -*-
"""Data model for a vehicle's equipment and crew slots.

Plain Python with no game imports. A game adapter (added later) will turn the
client's vehicle objects into these classes, so the overlay logic and its
tests work on plain data. Must run on Python 2.7 (the client) and Python 3
(the test runner).
"""
from __future__ import absolute_import, division, print_function

import numbers

EQUIPMENT = 'equipment'
CREW = 'crew'

#: All slot kinds, in display order.
SLOT_KINDS = (EQUIPMENT, CREW)


class Slot(object):
    """One equipment slot or one crew seat of a vehicle.

    kind      EQUIPMENT or CREW.
    index     Position within its kind, from 0, in the game's order.
    category  Equipment: the slot's category (for example 'firepower'), or
              None if the slot has none. Crew: the seat's role (for example
              'commander').
    item      What is in the slot: a device or tankman id, opaque to this
              model. None when the slot is empty.

    Treat instances as read-only values.
    """

    __slots__ = ('kind', 'index', 'category', 'item')

    def __init__(self, kind, index, category=None, item=None):
        if kind not in SLOT_KINDS:
            raise ValueError('unknown slot kind %r, expected one of %r' % (kind, SLOT_KINDS))
        if not isinstance(index, numbers.Integral) or isinstance(index, bool) or index < 0:
            raise ValueError('slot index must be an integer >= 0, got %r' % (index,))
        self.kind = kind
        self.index = int(index)
        self.category = category
        self.item = item

    @property
    def is_empty(self):
        return self.item is None

    def _key(self):
        return (self.kind, self.index, self.category, self.item)

    def __eq__(self, other):
        if not isinstance(other, Slot):
            return NotImplemented
        return self._key() == other._key()

    def __ne__(self, other):
        # Python 2 does not derive != from ==.
        result = self.__eq__(other)
        return result if result is NotImplemented else not result

    # Not hashable, the same on Python 2 and 3 (Python 3 implies this for
    # classes that define __eq__, Python 2 does not).
    __hash__ = None

    def __repr__(self):
        return 'Slot(%r, %r, category=%r, item=%r)' % self._key()


class VehicleSlots(object):
    """All equipment slots and crew seats of one vehicle.

    vehicle  The vehicle's identifier, opaque to this model.
    slots    Iterable of Slot. Stored sorted by kind (SLOT_KINDS order), then
             by index. Two slots of the same kind and index are an error.
    """

    def __init__(self, vehicle, slots):
        slots = tuple(slots)
        seen = set()
        for slot in slots:
            if not isinstance(slot, Slot):
                raise TypeError('expected Slot, got %r' % (slot,))
            key = (slot.kind, slot.index)
            if key in seen:
                raise ValueError('duplicate %s slot at index %d' % key)
            seen.add(key)
        self.vehicle = vehicle
        self.slots = tuple(sorted(slots, key=lambda s: (SLOT_KINDS.index(s.kind), s.index)))

    def of_kind(self, kind):
        """The slots of one kind, in index order."""
        if kind not in SLOT_KINDS:
            raise ValueError('unknown slot kind %r, expected one of %r' % (kind, SLOT_KINDS))
        return tuple(s for s in self.slots if s.kind == kind)

    def empty_slots(self, kind=None):
        """The empty slots of one kind, or of all kinds if kind is None."""
        slots = self.slots if kind is None else self.of_kind(kind)
        return tuple(s for s in slots if s.is_empty)

    def fill_count(self, kind):
        """(filled, total) for one kind: (2, 3) means 2 of 3 slots are used."""
        slots = self.of_kind(kind)
        filled = sum(1 for s in slots if not s.is_empty)
        return filled, len(slots)
