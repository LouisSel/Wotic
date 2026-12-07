# -*- coding: utf-8 -*-
"""Entry point of the Wotic Equipment Overlay mod.

How the client loads this file:
  tools/build.py compiles it with Python 2.7 and packs it to
  res/scripts/client/gui/mods/mod_wotic_equipment.pyc inside the .wotmod.
  During start-up the client's mod loader (the game's gui/mods/__init__.py)
  imports every gui/mods/mod_*.pyc, in alphabetical order, as
  ``gui.mods.<file name>`` and calls its init(). When the client shuts down
  it calls fini(). Errors raised here end up in <game>/game.log.

Keep this module small: it only connects the mod to the game. The mod's code
lives in the gui.wotic_equipment package.
"""
from __future__ import absolute_import, division, print_function

import logging

from gui.wotic_equipment import LOGGER_NAME, MOD_ID, __version__, game

_logger = logging.getLogger(LOGGER_NAME)
# Raise only this mod's own logger to INFO, so its messages show up whatever
# level the game sets on the root logger. The game's logging setup is not
# touched.
_logger.setLevel(logging.INFO)


#: (what, install, uninstall): parts set up independently, so one failing
#: part (for example after a game patch) does not stop the others.
_PARTS = (
    ('the tank setup button', game.install_setup_ui, game.uninstall_setup_ui),
    ('the crew role filter', game.install_crew_role_filter, game.uninstall_crew_role_filter),
    ('the test hotkeys', game.install_debug_hotkeys, game.uninstall_debug_hotkeys),
)


def init():
    """Called once by the client's mod loader, right after the import."""
    _logger.info('%s %s loaded', MOD_ID, __version__)
    for what, install, _ in _PARTS:
        try:
            install()
        except Exception:
            _logger.exception('could not install %s', what)


def fini():
    """Called once by the client's mod loader when the client shuts down."""
    for what, _, uninstall in reversed(_PARTS):
        try:
            uninstall()
        except Exception:
            _logger.exception('could not remove %s', what)
    _logger.info('%s %s unloaded', MOD_ID, __version__)
