# -*- coding: utf-8 -*-
"""Crew: open the game's own crew-member window for an empty seat, filtered.

Decided with the user on 2026-12-06 (option B): the game's "change crew
member" window already lists tankmen from other tanks, with portrait, skills
judged for the target tank and penalty markers. It greys out tankmen whose
tank is in battle and moves the chosen tankman directly. So the mod does
not rebuild it. It only opens that window for an empty seat, showing
tankmen "in tank" (on other tanks) of the seat's role.

Pure helpers; game.py makes the game calls. Names and values as in client
2.4.2.1: AccountSettings filter TANKMEN_LIST ('tankmenList'), the window's
storage key 'memberChange', filter groups ToggleGroupType.LOCATION
('location') and TANKMANROLE ('tankmanRole'), TankmanLocation.INTANK
('in_tank').
"""
from __future__ import absolute_import, division, print_function

#: The crew-member window's key inside the stored tankmen-list filters.
WINDOW_KEY = 'memberChange'
LOCATION_GROUP = 'location'
ROLE_GROUP = 'tankmanRole'
IN_TANK = 'in_tank'


def empty_seats(crew):
    """Indexes of the seats without a tankman, in seat order.

    crew: the vehicle's (seat index, tankman or None) pairs (Vehicle.crew).
    """
    return sorted(index for index, tankman in crew if tankman is None)


def with_location_in_tank(stored):
    """A copy of the stored tankmen-list filters in which the crew-member
    window shows only tankmen on other tanks. Other windows' filters are
    kept unchanged."""
    result = dict(stored or {})
    window = dict(result.get(WINDOW_KEY) or {})
    window[LOCATION_GROUP] = [IN_TANK]
    result[WINDOW_KEY] = window
    return result


def with_role(filters, role):
    """A copy of the window's default filters, limited to one tankman role."""
    result = dict(filters or {})
    result[ROLE_GROUP] = role
    return result
