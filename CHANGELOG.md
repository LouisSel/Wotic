# Changelog

All notable changes to this modpack are recorded here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versions follow `MAJOR.MINOR.PATCH`, per mod and for the modpack as a whole.

## [Unreleased]

### Added

- Project setup: repository layout, `modpack.toml` manifest, `local.toml`
  settings for the game folder, game version and Python 2.7.
- `tools/build.py`: builds reproducible `.wotmod` packages (or loose
  `res_mods` files), runs linters and tests on Python 3 and 2.7, and shows
  the resolved settings.
- Equipment Overlay (`com.wotic.equipment` 0.1.0): mod skeleton that loads
  through the client's mod loader and logs one line. Slot data model for
  equipment slots and crew seats. Placeholder ActionScript view.
- Unit tests with stand-ins for the game's module layout.
- Equipment Overlay: transfer logic for equipment. For each empty slot of
  the selected tank it lists the fitting devices on other tanks (any setup).
  Tanks in battle, queue or platoon, locked or damaged, and devices whose
  removal is not free are listed but blocked with the reason. A transfer
  demounts the device exactly like the game's "Demount" menu entry
  (switching an inactive setup in and back out when needed) and installs it
  from the depot. It never pays and never buys.
- Test hotkeys in the garage until the UI exists: Ctrl+Alt+Shift+F11 lists
  the options in `game.log`, Ctrl+Alt+Shift+1..9 moves one.
- Equipment Overlay, crew: opens the game's own "change crew member" window
  for an empty seat, filtered to tankmen on other tanks with that seat's
  role (the window already shows portrait, skills, penalties and in-battle
  state). Test hotkey: Ctrl+Alt+Shift+F12.
- `tools/decompile_reference.py`: decompiles parts of the installed client
  into the ignored `.game/src/` folder, for reading only.
- The equipment list says when a device type is already in the depot, so
  no tank has to give one up.
- Tank setup screen (Gameface): a "take from a tank" button on every
  equipment card the player has on other tanks. It opens a list of those
  tanks, with unusable ones greyed out and the reason shown. Choosing one
  demounts the device for free and selects it into the open empty slot;
  the player confirms with Apply. Needs the OpenWG.Gameface mod.
- Build: `ui/gameface/<mod>/` is packed to `res/gui/gameface/mods/wotic/<mod>/`.

### Removed

- The Flash placeholder (`ui/flash/`): the UI is Gameface.

### Fixed

- Installing the moved device failed in client 2.4.2.1: the game's
  `OptDeviceInstaller(install=True)` crashes (it reads a removed string
  resource). The mod now sends the same server request,
  `Inventory.equipOptionalDevice`, itself and shows its own notification.
  First in-game test: the device had been demounted for free and stayed in
  the depot. Nothing was lost.
- The equipment button did not appear: it was attached to the older tank
  setup screen, but client 2.4.2.1 shows the equipment list in the hangar
  loadout (`EquipmentsPresenter`, page `mono/hangar/main`). It is now
  attached there; the cards are recognised through the page's React
  component data. The page script reports what it found to `game.log`.
- The button still did not appear: the child view was set directly on the
  nested `EquipmentsPresenter`, so it never became part of the hangar page.
  It is now registered as a child component (`_registerChild`), as the game
  does with its own.
- Dropdown rows reacted only on their text: Gameface hit-tests only painted
  pixels. Rows now have a near-invisible background, and the dropdown picks
  the row from the pointer position, so the whole line is clickable.
  Messages to the player and the outcome of selecting into the slot are now
  also written to `game.log`.
- Dropdown rows could only be clicked while moving the mouse: the open
  dropdown was rebuilt about ten times a second (redrawing it counted as a
  page change, which triggered the next redraw). Gameface only re-checks the
  element under a resting pointer when it moves, so clicks hit stale rows.
  The dropdown is now redrawn only when its data changes, and the page
  watcher ignores changes inside the mod's own elements.
- No button on greyed-out cards such as bounty equipment that is not in the
  depot: the game greys a card out both when the device does not fit and
  when it cannot be bought. The button is now hidden only for devices that
  do not fit (`locked` in the card data).
- The list of tanks in the dropdown could not be scrolled: Gameface does
  not scroll by itself. Like the game's own lists, the list box now scrolls
  by script on the mouse wheel and has a draggable scrollbar.

Verified in game on 2026-12-07: three devices taken from other tanks in a
row (free demount, then selected into slots 1-3 of the open tank).
