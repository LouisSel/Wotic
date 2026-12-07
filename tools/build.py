"""Build, check and inspect the Wotic modpack.

    python tools/build.py build [--loose] [--game-version X] [--game-dir DIR] [--python27 EXE]
    python tools/build.py check [--strict]
    python tools/build.py info
    python tools/build.py clean

Needs Python 3.11 or newer. Building also needs Python 2.7, the client's
version, to compile the mods to .pyc. See docs/README.md.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

import wotmod

REPO = Path(__file__).resolve().parent.parent
TOOLS = REPO / 'tools'
BUILD_DIR = REPO / 'build'
DIST_DIR = REPO / 'dist'
PY27_HINT = ('Install Python 2.7.18 from https://www.python.org/downloads/release/python-2718/, '
             'then set [python27].path in local.toml or pass --python27.')


@dataclass
class Settings:
    manifest: wotmod.Manifest
    game_dir: Path | None
    game_dir_source: str
    game_version: str | None
    game_version_source: str
    python27: list[str] | None
    python27_source: str


# --- Settings --------------------------------------------------------------

def load_settings(args: argparse.Namespace) -> Settings:
    manifest = wotmod.parse_manifest(_read_toml(REPO / 'modpack.toml', required=True))
    local = _read_toml(REPO / 'local.toml', required=False)
    local_game = local.get('game', {})
    local_py27 = local.get('python27', {})

    game_dir, game_dir_source = None, 'not set'
    if args.game_dir:
        game_dir, game_dir_source = Path(args.game_dir), '--game-dir'
    elif local_game.get('dir'):
        game_dir, game_dir_source = Path(local_game['dir']), 'local.toml'

    game_version, version_source = None, 'not set'
    if args.game_version:
        game_version, version_source = args.game_version, '--game-version'
    elif local_game.get('version'):
        game_version, version_source = local_game['version'], 'local.toml'
    elif game_dir is not None and (game_dir / 'version.xml').is_file():
        text = (game_dir / 'version.xml').read_text(encoding='utf-8', errors='replace')
        game_version = wotmod.parse_game_version(text)
        version_source = 'version.xml in the game folder'
    if game_version is not None:
        wotmod.check_game_version(game_version)

    explicit = args.python27 or local_py27.get('path') or None
    python27 = find_python27(explicit)
    if python27 is None:
        py27_source = ('%s is not a Python 2.7 interpreter' % explicit if explicit else
                       r'searched: py -2.7, C:\Python27\python.exe, python2.7/python2 on PATH')
    else:
        py27_source = '--python27 / local.toml' if explicit else 'auto-detected'
    return Settings(manifest, game_dir, game_dir_source, game_version, version_source,
                    python27, py27_source)


def _read_toml(path: Path, required: bool) -> dict:
    if not path.is_file():
        if required:
            raise wotmod.PackagingError('%s not found' % path)
        return {}
    with path.open('rb') as handle:
        return tomllib.load(handle)


def find_python27(explicit: str | None) -> list[str] | None:
    """Return a command that runs Python 2.7, or None.

    An explicit path is the only candidate when given, so a wrong setting is
    reported instead of silently replaced.
    """
    if explicit:
        candidates = [[explicit]]
    else:
        candidates = []
        if shutil.which('py'):
            candidates.append(['py', '-2.7'])
        candidates.append([r'C:\Python27\python.exe'])
        for name in ('python2.7', 'python2'):
            found = shutil.which(name)
            if found:
                candidates.append([found])
    for command in candidates:
        if _python_version(command) == '2.7':
            return command
    return None


def _python_version(command: list[str]) -> str | None:
    try:
        result = subprocess.run(
            command + ['-c', 'import sys; print("%d.%d" % sys.version_info[:2])'],
            capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return result.stdout.strip() if result.returncode == 0 else None


def _has_module(command: list[str], module: str) -> bool:
    result = subprocess.run(command + ['-c', 'import ' + module], capture_output=True)
    return result.returncode == 0


def source_date_epoch() -> int:
    """Timestamp for every zip entry and .pyc header.

    SOURCE_DATE_EPOCH (the reproducible-builds convention) if set, else the
    zip minimum (1980-01-01), so builds do not depend on the clock.
    """
    value = os.environ.get('SOURCE_DATE_EPOCH')
    return int(value) if value else wotmod.ZIP_EPOCH


# --- Commands --------------------------------------------------------------

def cmd_build(args: argparse.Namespace, settings: Settings) -> int:
    if settings.python27 is None:
        print('error: no Python 2.7 (%s).\nThe client runs Python 2.7 and loads only .pyc '
              'files compiled by it.\n%s' % (settings.python27_source, PY27_HINT))
        return 1
    if settings.game_version is None:
        print('error: game version unknown. Set [game].dir (or [game].version) in local.toml, '
              'or pass --game-dir / --game-version.')
        return 1

    manifest, game_version = settings.manifest, settings.game_version
    problems = [problem for spec in manifest.mods
                for problem in wotmod.check_package_constants(REPO / 'src' / spec.key, spec)]
    if problems:
        print('error: package constants do not match modpack.toml:\n  ' + '\n  '.join(problems))
        return 1

    epoch = source_date_epoch()
    out_root = DIST_DIR / ('%s-%s_%s' % (manifest.namespace, manifest.version, game_version))
    _reset_dir(out_root)
    print('Building %s %s for game version %s (%s)'
          % (manifest.name, manifest.version, game_version, settings.game_version_source))

    for spec in manifest.mods:
        stage = BUILD_DIR / spec.key
        _reset_dir(stage)
        plan = wotmod.plan_mod(REPO, spec, manifest.namespace)
        files = wotmod.render_files(plan, _py27_compiler(settings.python27, stage, epoch))

        if args.loose:
            for archive_path, data in files.items():
                target = out_root / wotmod.loose_path(archive_path, game_version)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
            print('  %-12s %d file(s) -> res_mods/%s/' % (spec.key, len(files), game_version))
        else:
            target = out_root / 'mods' / game_version / spec.wotmod_name
            target.parent.mkdir(parents=True, exist_ok=True)
            data = wotmod.wotmod_bytes(wotmod.meta_xml(spec), files, epoch)
            target.write_bytes(data)
            print('  %-12s %s  sha256 %s'
                  % (spec.key, target.relative_to(out_root).as_posix(),
                     hashlib.sha256(data).hexdigest()[:16]))

        configs = REPO / 'res' / spec.key / 'configs'
        if configs.is_dir():
            target = out_root / 'mods' / 'configs' / manifest.namespace / spec.key
            shutil.copytree(configs, target)
            print('  %-12s configs -> %s/' % ('', target.relative_to(out_root).as_posix()))

    print('Install folder: %s\n(copy its contents into the game folder; see docs/README.md)'
          % out_root)
    return 0


def _py27_compiler(python27: list[str], stage: Path, epoch: int) -> wotmod.CompileFn:
    def compile_fn(planned: list[wotmod.PlannedFile]) -> dict[str, bytes]:
        jobs = []
        for item in planned:
            target = stage / item.archive_path
            target.parent.mkdir(parents=True, exist_ok=True)
            jobs.append({'src': str(item.source), 'dst': str(target), 'dfile': item.display_path})
        job_file = stage / 'compile-jobs.json'
        job_file.write_text(json.dumps({'timestamp': epoch, 'files': jobs}, indent=1),
                            encoding='utf-8')
        result = subprocess.run(
            python27 + ['-E', '-s', str(TOOLS / 'py27_compile.py'), 'compile', str(job_file)])
        if result.returncode != 0:
            raise wotmod.PackagingError('Python 2.7 compilation failed (see above)')
        return {item.archive_path: (stage / item.archive_path).read_bytes() for item in planned}
    return compile_fn


def _reset_dir(path: Path) -> None:
    # Only ever called on folders inside build/ and dist/.
    if not (path.is_relative_to(BUILD_DIR) or path.is_relative_to(DIST_DIR)):
        raise RuntimeError('refusing to delete %s' % path)
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True)


def cmd_check(args: argparse.Namespace, settings: Settings) -> int:
    """Lint and test with Python 3 (tooling) and Python 2.7 (the client)."""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE='1')
    py3 = [sys.executable]
    py27 = settings.python27
    results = []

    def run(label: str, command: list[str]) -> None:
        print('\n=== %s\n$ %s' % (label, ' '.join(command)), flush=True)
        code = subprocess.run(command, cwd=REPO, env=env).returncode
        results.append((label, 'PASS' if code == 0 else 'FAIL'))

    def skip(label: str, reason: str) -> None:
        results.append((label, 'SKIP (%s)' % reason))

    if _has_module(py3, 'flake8'):
        run('flake8, Python 3', py3 + ['-m', 'flake8', 'src', 'tests', 'tools'])
    else:
        skip('flake8, Python 3', 'pip install -r requirements-dev.txt')
    run('unit tests, Python 3', py3 + ['-m', 'unittest', 'discover', '-s', 'tests', '-t', '.'])

    if py27 is None:
        for label in ('syntax, Python 2.7', 'flake8, Python 2.7', 'unit tests, Python 2.7'):
            skip(label, 'Python 2.7 not found')
    else:
        run('syntax, Python 2.7',
            py27 + [str(TOOLS / 'py27_compile.py'), 'check', 'src', 'tests/mods'])
        if _has_module(py27, 'flake8'):
            run('flake8, Python 2.7', py27 + ['-m', 'flake8', 'src', 'tests/mods'])
        else:
            skip('flake8, Python 2.7', 'pip install -r requirements-dev-py27.txt with Python 2.7')
        run('unit tests, Python 2.7',
            py27 + ['-m', 'unittest', 'discover', '-s', 'tests/mods', '-t', '.'])

    print('\n=== Summary')
    for label, status in results:
        print('  %-24s %s' % (label, status))
    failed = any(status == 'FAIL' for _, status in results)
    skipped = any(status.startswith('SKIP') for _, status in results)
    if skipped and not failed:
        print('Some checks were skipped. Without the Python 2.7 checks, passing tests do not '
              'show that the code runs in the client.')
    return 1 if failed or (skipped and args.strict) else 0


def cmd_info(args: argparse.Namespace, settings: Settings) -> int:
    manifest = settings.manifest
    print('Modpack       %s %s (namespace "%s", ids "%s.*")'
          % (manifest.name, manifest.version, manifest.namespace, manifest.id_prefix))
    print('Python 3      %s (%s)' % (sys.version.split()[0], sys.executable))
    print('Python 2.7    %s (%s)'
          % (' '.join(settings.python27) if settings.python27 else '-', settings.python27_source))
    print('Game folder   %s (%s)' % (settings.game_dir or '-', settings.game_dir_source))
    print('Game version  %s (%s)' % (settings.game_version or '-', settings.game_version_source))
    if settings.game_dir and settings.game_version:
        for folder in ('mods', 'res_mods'):
            path = settings.game_dir / folder / settings.game_version
            state = 'exists' if path.is_dir() else 'missing'
            print('  %-11s %s (%s)' % (folder + '/', path, state))
    print('Mods')
    for spec in manifest.mods:
        print('  %-11s %s -> mods/%s/%s'
              % (spec.key, spec.package_id, settings.game_version or '<game-version>',
                 spec.wotmod_name))
    return 0


def cmd_clean(args: argparse.Namespace, settings: Settings) -> int:
    for path in (BUILD_DIR, DIST_DIR):
        if path.exists():
            shutil.rmtree(path)
            print('removed %s' % path)
    return 0


# --- Entry point -----------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument('--game-dir', help='game root folder (overrides local.toml)')
    common.add_argument('--game-version',
                        help='version folder name, e.g. 2.4.2.1 (overrides local.toml/version.xml)')
    common.add_argument('--python27', help='Python 2.7 interpreter (overrides local.toml)')

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest='command', required=True)
    build = commands.add_parser('build', parents=[common], help='build packages into dist/')
    build.add_argument('--loose', action='store_true',
                       help='write unpacked files for res_mods/<game-version>/ instead of .wotmod')
    build.set_defaults(handler=cmd_build)
    check = commands.add_parser('check', parents=[common],
                                help='run linters and tests on Python 3 and 2.7')
    check.add_argument('--strict', action='store_true', help='fail if any check was skipped')
    check.set_defaults(handler=cmd_check)
    commands.add_parser('info', parents=[common],
                        help='show the resolved settings').set_defaults(handler=cmd_info)
    commands.add_parser('clean', parents=[common],
                        help='delete build/ and dist/').set_defaults(handler=cmd_clean)
    args = parser.parse_args(argv)
    try:
        return args.handler(args, load_settings(args))
    except wotmod.PackagingError as error:
        print('error: %s' % error)
        return 1


if __name__ == '__main__':
    sys.exit(main())
