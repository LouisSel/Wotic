# -*- coding: utf-8 -*-
"""Hand-written stand-ins for client modules, for game_modules(extra_modules).

Each mimics only what the mod uses, with the names of client 2.4.2.1.
Nothing here is copied from the client.
"""
from __future__ import absolute_import, division, print_function

from tests.mods.gamestubs import fake_module


class FakeEvent(object):
    """Like the game's Event.Event: handlers added with += and removed with -=."""

    def __init__(self):
        self.handlers = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self

    def __isub__(self, handler):
        self.handlers.remove(handler)
        return self


def input_handler():
    """gui.InputHandler with g_instance.onKeyDown."""
    instance = fake_module('g_instance', onKeyDown=FakeEvent())
    return fake_module('gui.InputHandler', g_instance=instance)


def make_member_change_view_class(slotted=False):
    """A fresh stand-in for gui.impl.lobby.crew.member_change_view.MemberChangeView.

    Like the real window it computes its default filters in __init__ (after
    setting the private __requiredRole) and again when another seat is
    picked. A new class per test, because the mod patches the class.
    slotted=True gives instances without __dict__, to provoke errors.
    """
    class MemberChangeView(object):
        if slotted:
            __slots__ = ('_MemberChangeView__requiredRole', '_defaults', 'filters')

        def __init__(self, role, defaults=None):
            self.__requiredRole = role
            self._defaults = defaults or {}
            self.filters = self._getDefaultFilters()

        def _getDefaultFilters(self):
            return dict(self._defaults)

        def select_seat(self, role):
            self.__requiredRole = role
            self.filters = self._getDefaultFilters()

    return MemberChangeView


def member_change_view_module(view_class):
    return fake_module('gui.impl.lobby.crew.member_change_view', MemberChangeView=view_class)


class FakeAccountSettings(object):
    """AccountSettings with getFilter/setFilter on an in-memory store."""

    def __init__(self, store=None):
        self.store = store or {}

    def getFilter(self, name):
        return dict(self.store.get(name, {}))

    def setFilter(self, name, value):
        self.store[name] = value


def account_settings_module(settings):
    return fake_module('account_helpers.AccountSettings', AccountSettings=settings,
                       TANKMEN_LIST='tankmenList')


def event_dispatcher_module(on_show):
    """gui.shared.event_dispatcher whose showChangeCrewMember calls on_show."""
    return fake_module('gui.shared.event_dispatcher', showChangeCrewMember=on_show)


class FakeBigWorld(object):
    """BigWorld.callback / cancelCallback that only record the calls."""

    def __init__(self):
        self.callbacks = []

    def callback(self, delay, function):
        self.callbacks.append((delay, function))
        return len(self.callbacks)

    def cancelCallback(self, callback_id):
        pass


def bigworld_module(bigworld):
    return fake_module('BigWorld', callback=bigworld.callback,
                       cancelCallback=bigworld.cancelCallback)


# --- Gameface view framework, for setup_ui.py ---------------------------------

class FakeViewModel(object):
    """frameworks.wulf.ViewModel: indexed properties and commands."""

    def __init__(self, properties=0, commands=0):
        self.declared = (properties, commands)
        self.names = []
        self.values = []
        self.commands = {}

    def _initialize(self):
        pass

    def _addStringProperty(self, name, value):
        self.names.append(name)
        self.values.append(value)

    _addBoolProperty = _addStringProperty

    def _addCommand(self, name):
        self.commands[name] = FakeEvent()
        return self.commands[name]

    def _setString(self, index, value):
        self.values[index] = value

    _setBool = _setString

    def get(self, name):
        return self.values[self.names.index(name)]


class FakeViewComponent(object):
    """gui.impl.pub.view_component.ViewComponent: creates and initialises its model."""

    def __init__(self, layoutID=0, model=None, **kwargs):
        self.layoutID = layoutID
        self._model = model()
        self._model._initialize()

    def getViewModel(self):
        return self._model

    def _onLoading(self, *args, **kwargs):
        pass

    def _finalize(self):
        pass


def make_ammunition_setup_view_class():
    """A fresh stand-in for HangarAmmunitionSetupView. Like the real one it
    inherits _onLoading instead of defining it."""
    class BaseHangarAmmunitionSetupView(object):

        def __init__(self):
            self.loaded_with = None
            self.children = []

        def _onLoading(self, **kwargs):
            self.loaded_with = kwargs

        def setChildView(self, layout_id, view):
            self.children.append((layout_id, view))

    class HangarAmmunitionSetupView(BaseHangarAmmunitionSetupView):
        pass

    return HangarAmmunitionSetupView


def make_equipments_presenter_class():
    """A fresh stand-in for the hangar loadout's EquipmentsPresenter. Like the
    real one it inherits _initChildren and _registerChild (from ViewComponent);
    it has no setChildView of its own to call (the real one must not be used
    for children of a non-root component)."""
    class ViewComponentBase(object):

        def __init__(self):
            self.children_inited = False
            self.children = []

        def _initChildren(self):
            self.children_inited = True

        def _registerChild(self, position_id, view):
            self.children.append((position_id, view))

    class EquipmentsPresenter(ViewComponentBase):
        pass

    return EquipmentsPresenter


#: What R.mods.wotic.equipment.views.EquipmentTransfer() returns in the tests.
LAYOUT_ID = 4242


def setup_ui_modules(presenter_class, setup_view_class, inject_calls, bigworld):
    """Every client module setup_ui.install() imports, as stand-ins.
    inject_calls collects the gf_mod_inject calls. Pass None for a screen
    class to leave its module out (as if a patch had removed it)."""
    def gf_mod_inject(model, name, styles=None, scripts=None, modules=None):
        inject_calls.append((model, name, styles, modules))

    views = fake_module('views', EquipmentTransfer=lambda: LAYOUT_ID)
    r_tree = fake_module('R', mods=fake_module('mods', wotic=fake_module(
        'wotic', equipment=fake_module('equipment', views=views))))
    modules = {
        'openwg_gameface': fake_module('openwg_gameface', gf_mod_inject=gf_mod_inject),
        'gui.impl.gen': fake_module('gui.impl.gen', R=r_tree),
        'gui.impl.pub.view_component':
            fake_module('view_component', ViewComponent=FakeViewComponent),
        'frameworks.wulf': fake_module('frameworks.wulf', ViewModel=FakeViewModel),
        'BigWorld': bigworld_module(bigworld),
    }
    if presenter_class is not None:
        modules['gui.impl.lobby.hangar.presenters.equipments_presenter'] = fake_module(
            'equipments_presenter', EquipmentsPresenter=presenter_class)
    if setup_view_class is not None:
        modules['gui.impl.lobby.tank_setup.ammunition_setup.hangar'] = fake_module(
            'hangar', HangarAmmunitionSetupView=setup_view_class)
    return modules
