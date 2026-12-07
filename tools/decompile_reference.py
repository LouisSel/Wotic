"""Decompile parts of the installed client's scripts into .game/src/, for reading.

    python tools/decompile_reference.py [--game-dir DIR] [PREFIX ...]

Reads <game>/res/packages/scripts.pkg and writes one .py per .pyc under the
given prefixes (defaults: the modules this modpack works with) to .game/src/.
The output is the game's code: it stays in .game/, which git ignores, and is
never copied into the repository. Re-run it after a game patch (delete
.game/src first) to see what changed.

Needs the optional tool uncompyle6 (GPL-3.0) in the Python 3 environment:
    pip install uncompyle6
"""
from __future__ import annotations

import argparse
import io
import sys
import tomllib
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
OUT_DIR = REPO / '.game' / 'src'
DEFAULT_PREFIXES = (
    'scripts/client/gui/shared/gui_items/',
    'scripts/client/gui/shared/utils/requesters/',
    'scripts/client/gui/shared/money.pyc',
    'scripts/client/gui/impl/lobby/tank_setup/',
    'scripts/client/gui/impl/lobby/crew/',
    'scripts/client/gui/Scaleform/daapi/view/lobby/tank_setup/',
    'scripts/client/gui/mods/',
    'scripts/client/gui/InputHandler.pyc',
    'scripts/client/gui/SystemMessages.pyc',
    'scripts/client/skeletons/gui/shared/',
    'scripts/client/skeletons/gui/game_control.pyc',
    'scripts/client/helpers/dependency.pyc',
    'scripts/client/CurrentVehicle.pyc',
    'scripts/client/game.pyc',
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--game-dir', help='game root folder (default: [game].dir in local.toml)')
    parser.add_argument('prefixes', nargs='*', help='paths inside scripts.pkg to decompile')
    args = parser.parse_args()
    try:
        from uncompyle6.main import decompile
        from xdis import load_module_from_file_object
    except ImportError:
        print('error: uncompyle6 is not installed (pip install uncompyle6)')
        return 1

    game_dir = args.game_dir
    if not game_dir and (REPO / 'local.toml').is_file():
        with (REPO / 'local.toml').open('rb') as handle:
            game_dir = tomllib.load(handle).get('game', {}).get('dir')
    if not game_dir:
        print('error: no game folder: pass --game-dir or set [game].dir in local.toml')
        return 1
    package = Path(game_dir) / 'res' / 'packages' / 'scripts.pkg'
    prefixes = tuple(args.prefixes) or DEFAULT_PREFIXES

    done = failed = skipped = 0
    with zipfile.ZipFile(package) as archive:
        names = [n for n in archive.namelist() if n.endswith('.pyc') and n.startswith(prefixes)]
        for name in names:
            target = OUT_DIR / name[:-1]
            if target.exists():
                skipped += 1
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                loaded = load_module_from_file_object(io.BytesIO(archive.read(name)), name)
                version, code, is_pypy, magic_int = loaded[0], loaded[3], loaded[4], loaded[2]
                buffer = io.StringIO()
                decompile(code, bytecode_version=version, out=buffer, is_pypy=is_pypy,
                          magic_int=magic_int)
                target.write_text(buffer.getvalue(), encoding='utf-8')
                done += 1
            except Exception as error:  # keep going; leave a marker file
                target.write_text('# DECOMPILE FAILED: %r\n' % (error,), encoding='utf-8')
                failed += 1
    print('decompiled %d, failed %d, already there %d (of %d) into %s'
          % (done, failed, skipped, len(names), OUT_DIR))
    return 0


if __name__ == '__main__':
    sys.exit(main())
