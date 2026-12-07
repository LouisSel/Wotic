# -*- coding: utf-8 -*-
"""Data for the tank setup button (EquipmentTransfer.js), as plain JSON.

Pure functions: setup_ui.py sends the result to the Gameface page as one
JSON string. Keys and values are what EquipmentTransfer.js reads:

    {"<device intCD>": {
        "name": "Coated Optics Class 1",
        "inDepot": 1,
        "sources": [
            {"inv": 190, "tank": "Char Futur 4", "setup": 1, "slot": 3,
             "switch": false, "blocked": null},
            {"inv": 77, "tank": "E 100", "setup": 1, "slot": 2,
             "switch": false, "blocked": "in battle"},
            ...]}}

setup and slot are counted from 1, as the game shows them. "blocked" is
null when the tank can give the device up, otherwise the reason as text.
"""
from __future__ import absolute_import, division, print_function

import json

from .debug import REASON_TEXT, format_cost
from .transfer import REMOVAL_COSTS


def blocked_text(source):
    """Why a source cannot be used, as shown in the dropdown; None if it can."""
    if source.available:
        return None
    if source.blocked_by == REMOVAL_COSTS:
        return 'removal costs %s' % format_cost(source.removal_cost)
    return REASON_TEXT.get(source.blocked_by, source.blocked_by)


def payload(groups):
    """{intCD string: entry} for a list of DeviceSources."""
    result = {}
    for group in groups:
        result[str(group.device_cd)] = {
            'name': group.device_name,
            'inDepot': group.in_depot,
            'sources': [{
                'inv': source.vehicle_inv_id,
                'tank': source.vehicle_name,
                'setup': source.setup_index + 1,
                'slot': source.slot_index + 1,
                'switch': not source.in_active_setup,
                'blocked': blocked_text(source),
            } for source in group.sources],
        }
    return result


def payload_json(groups):
    """payload() as an ASCII-only JSON string (safe for any device or tank name)."""
    return json.dumps(payload(groups), ensure_ascii=True, sort_keys=True)


def find_source(groups, device_cd, vehicle_inv_id):
    """The EquipmentSource for one device on one tank, or None."""
    for group in groups:
        if group.device_cd != device_cd:
            continue
        for source in group.sources:
            if source.vehicle_inv_id == vehicle_inv_id:
                return source
    return None
