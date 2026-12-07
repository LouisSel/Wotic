# Wotic: World of Tanks modpack

Wotic is a modpack of World of Tanks client mods. Each mod is built into its
own `.wotmod` package.

| Mod | Package | Status |
|---|---|---|
| Equipment Overlay | `com.wotic.equipment` | "Take from a tank" button on the equipment cards of the tank setup (first version, in testing); crew shortcut; test hotkeys. |

Mods in this pack follow the
[Fair Play Policy](https://worldoftanks.eu/en/content/guide/fair_play/prohibited_mods/):
they must give no gameplay advantage that the official rules forbid.

---

## Facts this setup relies on

Checked on 2026-12-06 against the EU client in `C:\Games\World_of_Tanks_EU`:

| Fact | Value | How it was checked |
|---|---|---|
| Client Python | 2.7 | `win64\python27.dll`; the mod loader in `scripts.pkg` is 2.7 bytecode |
| Game version folder | `2.4.2.1` | `version.xml`: `v.2.4.2.1 #1011` (client updated that day) |
| Package format | zip, STORED, directory entries, `meta.xml` at root | installed third-party `.wotmod` files |
| Mod entry points | `res/scripts/client/gui/mods/mod_*.pyc`, `init()` / `fini()` | the client's `gui/mods` loader |
| Client log | `<game>\game.log`. The old `python.log` is no longer written. Mod lines look like `[INFO] [Main] [SCRIPT] [wotic.equipment] ...` | first in-game test of this mod |

The version folder changes with every patch, so the build never hardcodes it.
See [After a game patch](#after-a-game-patch).

---

## Install (players)

1. Find the game folder: the one with `WorldOfTanks.exe`. Find the game
   version: open `version.xml` in that folder and look for `v.2.4.2.1` →
   the version folder is `2.4.2.1`.
2. Copy `com.wotic.equipment_<version>.wotmod` into
   `<game>\mods\<game-version>\`, for example
   `C:\Games\World_of_Tanks_EU\mods\2.4.2.1\`.
3. For the button in the tank setup screen, also install
   **OpenWG.Gameface** (a separate community mod, MIT license):
   download `net.openwg.gameface_<version>.wotmod` from
   <https://gitlab.com/openwg/wot.gameface/-/releases> (tested: v1.2.2) and
   copy it into the same folder. Without it, everything except the button
   still works.
4. Start the game.

If you have a build folder (`dist\wotic-<version>_<game-version>\`), copy its
**contents** into the game folder instead: it holds the same `mods\...`
structure.

## Uninstall (players)

1. Close the game.
2. Delete `<game>\mods\<game-version>\com.wotic.*.wotmod`.
3. Optional: delete `<game>\mods\configs\wotic\` (settings; none exist yet).
4. If you used a loose development install, also delete from
   `<game>\res_mods\<game-version>\scripts\client\gui\`:
   `mods\mod_wotic_*.pyc` and the `wotic_*` folders.
5. Optional: delete `net.openwg.gameface_*.wotmod`, unless another mod you
   use needs it.

Nothing else is changed by Wotic.

## Take equipment from another tank (tank setup screen)

1. In the garage, open the tank setup and click an **empty** equipment slot.
2. Cards of devices that sit on your other tanks get a small button in the
   top-right corner: the number of tanks it can be taken from right now,
   and an arrow.
3. Click it: a list of those tanks opens. Tanks that cannot give it up are
   greyed out with the reason (in battle, in a queue or platoon, needs
   repair, or removal costs gold/bonds/...). If the device is also in your
   depot, the list says so: then just select the card.
4. Click a tank. The mod demounts the device from it for free (switching
   that tank to the right setup and back if needed). It then puts the
   device into your empty slot, as if you had selected the card.
5. Press the game's **Apply** button to install it, as for any change.

The mod never pays and never buys: removals that cost something are not
offered, and the device is in your depot before it is selected.

## Check that it loads

After starting the client, open `<game>\game.log` and search for
`com.wotic.equipment`. You should find a line ending in
`com.wotic.equipment 0.1.0 loaded`. If the mod fails to load, the error
(usually an `ImportError` or a traceback) is in the same file.

## Test the equipment transfer (until the UI exists)

In the garage, select a tank with an empty equipment slot in its active
setup, then:

1. Press **Ctrl+Alt+Shift+F11**. `game.log` gets a list like:
   ```
   Equipment sources for IS-7 (active setup):
     empty slot 3:
       [1] Gun Rammer <- T-62A (setup 1, slot 2): ready
       [2] Gun Rammer <- Obj. 140 (setup 2, slot 1): ready, switches the tank to setup 2 and back
       [-] Gun Rammer <- E 100 (setup 1, slot 1): blocked: in battle
       [-] Gun Rammer <- T110E5 (setup 1, slot 3): blocked: removal costs 10 gold
   ```
2. Press **Ctrl+Alt+Shift+<number>** to move that device into the empty
   slot. The game shows its usual notifications. The log gets a step by step
   report.

Rules: the mod only takes devices whose removal is free (removable devices,
or free through WoT Plus). It never buys. Before each step it checks the
current state again, and refuses if anything changed. If a step fails, the
tank it switched to another setup is switched back.

## Test the crew shortcut (until the UI exists)

Select a tank with an empty crew seat and press **Ctrl+Alt+Shift+F12**. The
game's own "change crew member" window opens for the first empty seat. It
shows only tankmen **on other tanks**, of that seat's **role**. The window
does the rest: portrait, skills for this tank, penalty markers, greyed-out
tankmen whose tank is in battle, and moving the chosen one.

The "in tank" location filter is the window's own remembered filter. It
stays set afterwards, also when you open the window the normal way, until
you change it in the window. The role filter applies only when the mod
opens the window.

---

## Build (developers)

### Requirements

| Tool | Why | Notes |
|---|---|---|
| Python 3.11 or newer | runs `tools/build.py` and the tests | uses `tomllib` (3.11+) |
| Python 2.7 (2.7.18) | compiles the mods to `.pyc` and runs the 2.7 checks | the client is 2.7; only 2.7 bytecode loads. [Download](https://www.python.org/downloads/release/python-2718/) |
| flake8 7.5.0 (Python 3) | linter | `requirements-dev.txt` |
| flake8 3.9.2 (Python 2.7) | linter that parses like the client | `requirements-dev-py27.txt` |
| git | version control | |

The mods have no runtime dependencies: the client offers only its own
Python 2.7 standard library and game modules.

### One-time setup

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
C:\Python27\python.exe -m pip install -r requirements-dev-py27.txt
copy local.example.toml local.toml   # then set [game].dir (and [python27].path if needed)
.venv\Scripts\python tools\build.py info
```

`info` shows what the build will use: Python 2.7, game folder, game version
and output names.

### Commands

```powershell
.venv\Scripts\python tools\build.py check          # lint + tests, Python 3 and 2.7
.venv\Scripts\python tools\build.py build          # .wotmod packages into dist\
.venv\Scripts\python tools\build.py build --loose  # unpacked files for res_mods\ instead
.venv\Scripts\python tools\build.py clean          # delete build\ and dist\
```

Every command accepts `--game-dir`, `--game-version` and `--python27`, which
override `local.toml`.

The game version is resolved in this order: `--game-version`,
`[game].version` in `local.toml`, then `version.xml` in the game folder.

### Output

```
dist\wotic-0.1.0_2.4.2.1\                  <- copy the contents into the game folder
  mods\2.4.2.1\com.wotic.equipment_0.1.0.wotmod
  mods\configs\wotic\<mod>\...             (only when a mod has configs)
```

With `--loose`, the same files are written unpacked to
`dist\wotic-...\res_mods\2.4.2.1\scripts\client\gui\...` for quick testing.
Do not install both forms at the same time, or the mod loads twice.

### Reproducible builds

The same sources, Python 2.7 and Python 3 versions give byte-identical
packages. The build prints a hash per package so you can compare. Details:

- zip entries are sorted, uncompressed, with fixed timestamps and attributes;
- `.pyc` headers get a fixed timestamp instead of the source file's mtime;
- compiled code records the in-game path (`scripts/client/gui/...`), not the
  local checkout path;
- the timestamp is `SOURCE_DATE_EPOCH` if set, else 1980-01-01.

### Packaging tools that were considered

| Option | Verdict |
|---|---|
| [`setuptools-wotmod`](https://github.com/jhakonen/setuptools-wotmod) | Rejected. It needs a `setup.py` per mod, ties the build to the setuptools/distutils command API, puts all Python files under `gui/mods/`, and has no place for Flash or config files. |
| [`wg-mod`](https://github.com/gabrielhamel/wg-mod) (Rust CLI) | Rejected for now. It needs a Rust toolchain, uses one project per mod rather than a modpack, its ActionScript builder is still listed as planned, and the last release seen is 0.9.1 (Oct 2024). Worth a second look once the AS3 build is needed. |
| Own zip-based script (`tools/`) | **Chosen.** About 600 lines, standard library only, handles several mods in one repository, deterministic, tested, and easy to change when the client does. |

---

## After a game patch

1. Let the game update. `tools/build.py info` now shows the new version
   folder (read from `version.xml`).
2. Rebuild: `tools\build.py build`.
3. Install into the new `mods\<new-version>\` folder. The old version folder
   is no longer read by the client.
4. Test in game: patches can change the game modules a mod uses.

## Troubleshooting

| Symptom | Check |
|---|---|
| No `loaded` line in `game.log` | Is the `.wotmod` in the folder of the **current** version? Is it a real build, not an old one? |
| `ImportError` in `game.log` | Was the build made with Python 2.7? Is a stale loose copy in `res_mods\` shadowing it? |
| `build` says Python 2.7 is missing | Install 2.7.18, then set `[python27].path` in `local.toml`. |
