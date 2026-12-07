# -*- coding: utf-8 -*-
"""Wotic Equipment Overlay: equipment and crew slots of the vehicle in the garage.

In the client this package is imported as ``gui.wotic_equipment``: the build
packs it to res/scripts/client/gui/wotic_equipment/. Inside the package, use
relative imports only (``from .slots import Slot``), so the code does not
depend on where it is mounted.
"""
from __future__ import absolute_import, division, print_function

#: Package id written to meta.xml; tools/build.py checks it against modpack.toml.
MOD_ID = 'com.wotic.equipment'

#: Mod version; tools/build.py checks it against [mods.equipment] in modpack.toml.
__version__ = '0.1.0'

#: Name of this mod's logger.
LOGGER_NAME = 'wotic.equipment'
