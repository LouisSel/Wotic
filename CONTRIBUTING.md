# Development notes

Setup, build, install and uninstall steps are in [docs/README.md](docs/README.md).
This file covers how the code is organised and the rules for changing it.

## Layout

```
modpack.toml          modpack and per-mod metadata (ids, versions, names)
local.example.toml    template for local.toml: game folder, game version, Python 2.7
src/<key>/            Python 2.7 code of one mod
  mod_wotic_<key>.py    entry point -> res/scripts/client/gui/mods/
  wotic_<key>/          the mod's package -> res/scripts/client/gui/wotic_<key>/
ui/gameface/<key>/    Gameface page files (js/css/html) -> res/gui/gameface/mods/wotic/<key>/
res/<key>/            package/ (into the .wotmod, e.g. gui/gen_resources/*.json) and
                      configs/ (user settings)
tools/                build.py (CLI), wotmod.py (packaging), py27_compile.py,
                      decompile_reference.py (optional, for reading the client)
tests/mods/           tests of mod code; run on Python 2.7 and 3
tests/tools/          tests of the build tooling; Python 3 only
docs/                 user and developer documentation
build/, dist/         build output (ignored)
```

Why it is organised by mod key in every top-level folder: each mod becomes its
own `.wotmod`, so the build can find all of one mod's files from its key.
Adding a mod never touches another mod's files.

## Inside the equipment mod

```
src/equipment/
  mod_wotic_equipment.py   entry point: init()/fini(), installs the parts below
  wotic_equipment/
    transfer.py   equipment rules: find sources for an empty slot, plan the steps, run them
    crew.py       crew helpers: empty seats, filters for the game's crew-member window
    game_read.py  turns the client's vehicle/device objects into transfer.py data
    game.py       talks to the game: reading, requests, crew window, hotkeys
    setup_ui.py   the tank setup button: hook, child view/model, TakeController
    ui_data.py    the JSON the page script reads
    debug.py      text for game.log and option numbers for the test hotkeys
    slots.py      generic slot model (kept for the overlay)
ui/gameface/equipment/
  EquipmentTransfer.js/.css   button and dropdown, injected into the tank setup page
  EquipmentTransfer.html      layout of the invisible child view
res/equipment/package/gui/gen_resources/com.wotic.equipment.json
                              declares that layout (R.mods.wotic.equipment.views...)
```

Covered by tests: `transfer.py`, `crew.py`, `game_read.py`, `ui_data.py`,
`debug.py`, the button logic (`TakeController`) and the hooks of
`setup_ui.py` and `game.py` (crew window, hotkeys). The tests use the
stand-ins in `tests/mods/fake_client.py`. Not covered: the real equipment
requests and the page script. Test those in game (see docs/README.md). A
test checks that the layout id, page path and model name agree across the
JSON, Python and JS files.

## Reading the client's code

To use the game's API you need to read its scripts. Run
`tools/decompile_reference.py` (optional tool: `pip install uncompyle6`,
GPL-3.0) to decompile the relevant parts of your installed client into
`.game/src/`. That folder is ignored by git. Read it, but never copy its
code into `src/`. After a game patch, delete `.game/src/` and run the tool
again to see what changed.

## Adding a mod

1. Add a `[mods.<key>]` table to `modpack.toml` (name, version, description).
2. Create `src/<key>/mod_wotic_<key>.py` with `init()` and `fini()`, and the
   package `src/<key>/wotic_<key>/__init__.py` with `MOD_ID` and
   `__version__`. Copy the equipment mod for the pattern.
3. Add tests under `tests/mods/`.
4. Run `tools\build.py check`, then `tools\build.py build`.

The build refuses files that do not fit the conventions. This keeps a stray
file from landing in the client, or replacing one of the game's modules.

## Python rules for mod code (`src/`, `tests/mods/`)

The client runs **Python 2.7**. The tests also run the same code on Python 3.
So write code that works on both:

- Start each module with
  `from __future__ import absolute_import, division, print_function`.
- No f-strings, type annotations, keyword-only arguments, `nonlocal`,
  `yield from`, `async`, or other syntax added after Python 2.7.
- New-style classes: `class Foo(object):`. Define `__ne__` along with
  `__eq__`.
- Strings: the game mostly passes byte strings (`str` in 2.7). Do not use
  `unicode_literals`. Convert explicitly at the edges where it matters.
- No third-party packages and no compiled extensions (`.pyd`): the client
  has only its own standard library and game modules.
- Inside a mod's package, use relative imports (`from .slots import Slot`).
  The entry point imports the package by its in-game name
  (`from gui.wotic_equipment import ...`).
- Keep game access in thin adapter modules. Data models and logic import no
  game modules, so they can be tested headless. When code needs a game
  module, add a hand-written fake in `tests/mods/gamestubs.py`. Never copy
  game code into the repository.
- Hook into the game only in documented, reversible ways, and undo every
  subscription in `fini()`.

`tools/build.py check` runs the Python 2.7 syntax check, flake8 and the
tests on Python 2.7. The Python 3 runs alone do not prove the code works in
the client.

## Tooling code (`tools/`, `tests/tools/`)

Python 3.11+ with the standard library only. Exception: `tools/py27_compile.py`
runs under Python 2.7 and must stay valid on both versions.

## Game files and fair play

- Never commit, copy or redistribute files from the game client: scripts
  (compiled or decompiled), SWF/SWC libraries, images, XML, localisation.
  The `.gitignore` blocks the usual suspects. Keep local reference copies
  under `.game/` (ignored).
- Follow the [Fair Play Policy](https://worldoftanks.eu/en/content/guide/fair_play/prohibited_mods/).
  Information shown **only in the garage** is generally allowed. Anything
  shown **in battle** must be checked against the prohibited list first.
  Examples of forbidden things: enemy reload timers, enemy positions the
  client does not show, aim-point indicators, shooting automation. If a
  feature is borderline, stop and decide explicitly before building it.

## Versions and changelog

- Each mod has its own version in `modpack.toml`, mirrored by `__version__`
  in its package. The build fails if they differ. Use `MAJOR.MINOR.PATCH`.
- `[modpack].version` is the release version of the whole pack.
- Record every user-visible change under `Unreleased` in `CHANGELOG.md`.
  Move it under a version heading when releasing.
