# -*- coding: utf-8 -*-
"""Stand-ins for the game, so mod code can be imported and run headless.

The client imports a mod's entry point as ``gui.mods.mod_<name>`` and its
packages as ``gui.<package>``. game_modules() puts empty ``gui`` and
``gui.mods`` packages into sys.modules, with the mod's source folder as their
__path__, so tests import the mod under the same names the game uses. Fake
game modules (BigWorld, helpers, ...) are passed in as extra_modules once mod
code needs them; write them here, never copy them from the client.

Must run on Python 2.7 and 3.
"""
from __future__ import absolute_import, division, print_function

import contextlib
import importlib
import logging
import os
import sys
import types

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir, os.pardir))
SRC_ROOT = os.path.join(REPO_ROOT, 'src')


def mod_source_dir(mod_key):
    """The source folder of one mod: src/<mod_key>/."""
    path = os.path.join(SRC_ROOT, mod_key)
    if not os.path.isdir(path):
        raise ValueError('no mod source folder %s' % path)
    return path


def import_source(mod_key, module_name):
    """Import a module from src/<mod_key>/ by its plain name, for code that
    does not depend on the game (for example the data model)."""
    path = mod_source_dir(mod_key)
    if path not in sys.path:
        sys.path.insert(0, path)
    return importlib.import_module(module_name)


def fake_package(name, path):
    """An empty package module whose submodules are looked up in path."""
    module = types.ModuleType(name)
    module.__path__ = [path]
    return module


def fake_module(name, **attributes):
    """A module object with the given attributes, for extra_modules."""
    module = types.ModuleType(name)
    module.__dict__.update(attributes)
    return module


@contextlib.contextmanager
def game_modules(mod_key, extra_modules=None):
    """Install fake ``gui`` and ``gui.mods`` packages, plus extra_modules
    ({dotted name: module}), for the duration of the block. Missing parent
    packages of extra modules are added as empty packages (Python 2.7 needs
    every parent). Afterwards sys.modules is restored, so no fake leaks into
    other tests."""
    source = mod_source_dir(mod_key)
    fakes = {'gui': fake_package('gui', source), 'gui.mods': fake_package('gui.mods', source)}
    fakes['gui'].mods = fakes['gui.mods']
    fakes.update(extra_modules or {})
    for name in list(fakes):
        parts = name.split('.')
        for end in range(1, len(parts)):
            parent = '.'.join(parts[:end])
            if parent not in fakes:
                fakes[parent] = fake_package(parent, os.path.join(source, '__no_such_dir__'))
    # Like the real import system, make each submodule an attribute of its
    # package: Python 2.7 needs that for "from gui import InputHandler".
    for name, module in fakes.items():
        if '.' in name:
            parent, _, child = name.rpartition('.')
            setattr(fakes[parent], child, module)
    saved = dict(sys.modules)
    sys.modules.update(fakes)
    try:
        yield
    finally:
        for name in list(sys.modules):
            if name not in saved:
                del sys.modules[name]
        sys.modules.update((name, saved[name]) for name in fakes if name in saved)


class SimulatedModLoader(object):
    """Does with src/<mod_key>/ what the client's mod loader does with
    res/scripts/client/gui/mods/: imports every mod_*.py as gui.mods.<name>,
    in alphabetical order, and calls its init(); unload() calls fini().
    Use it inside game_modules()."""

    def __init__(self, mod_key):
        self.source = mod_source_dir(mod_key)
        self.modules = []

    def load(self):
        names = sorted(name[:-len('.py')] for name in os.listdir(self.source)
                       if name.startswith('mod_') and name.endswith('.py'))
        for name in names:
            module = importlib.import_module('gui.mods.' + name)
            self.modules.append(module)
            if hasattr(module, 'init'):
                module.init()
        return list(self.modules)

    def unload(self):
        for module in self.modules:
            if hasattr(module, 'fini'):
                module.fini()


class _ListHandler(logging.Handler):

    def __init__(self):
        logging.Handler.__init__(self)
        self.messages = []

    def emit(self, record):
        self.messages.append(record.getMessage())


@contextlib.contextmanager
def captured_log(logger_name):
    """Collect the messages logged to one logger during the block.
    (unittest's assertLogs does not exist on Python 2.7.)"""
    handler = _ListHandler()
    logger = logging.getLogger(logger_name)
    old_level, old_propagate = logger.level, logger.propagate
    logger.setLevel(logging.INFO)
    logger.propagate = False  # keep expected errors out of the test output
    logger.addHandler(handler)
    try:
        yield handler.messages
    finally:
        logger.removeHandler(handler)
        logger.setLevel(old_level)
        logger.propagate = old_propagate
