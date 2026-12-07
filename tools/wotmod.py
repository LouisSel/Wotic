"""Packaging library for World of Tanks .wotmod files, used by build.py.

Facts this module relies on, checked during project setup against client
2.4.2.1 and against third-party packages installed in that client:

- A .wotmod is a zip archive that the client loads from mods/<game-version>/.
  All entries are STORED (no compression), and every directory has its own
  entry.
- meta.xml at the archive root holds <id>, <version>, <name> and <description>.
- res/ inside the archive mirrors the game's res/ tree and is merged into it.
- The client runs Python 2.7 and loads only compiled .pyc files from packages.
- The client's mod loader imports res/scripts/client/gui/mods/mod_*.pyc as
  gui.mods.mod_* and calls their init() and fini(). Helper packages sit next
  to the game's own packages, in res/scripts/client/gui/<package>/.

Everything here is pure Python 3 and deterministic: the same inputs give
byte-identical packages. Compiling .py to Python 2.7 .pyc is the caller's job
(build.py runs a Python 2.7 interpreter). It is passed in as a function so
that tests can stand in for it.
"""
from __future__ import annotations

import io
import re
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Callable, Iterable, Mapping
from xml.sax.saxutils import escape

SCRIPTS_ROOT = 'res/scripts/client'
#: Where the client's mod loader looks for mod_*.pyc entry points.
ENTRY_DIR = SCRIPTS_ROOT + '/gui/mods'
#: Where helper packages go: next to the game's own gui packages.
PACKAGE_DIR = SCRIPTS_ROOT + '/gui'
#: Where mods put their Gameface pages, scripts and styles
#: (served to the UI as coui://gui/gameface/mods/...).
GAMEFACE_MODS_DIR = 'res/gui/gameface/mods'

#: Archive paths that would replace one of the game's own modules. Never packed.
FORBIDDEN_PATHS = frozenset(
    '%s/__init__.%s' % (folder, ext)
    for folder in (SCRIPTS_ROOT, PACKAGE_DIR, ENTRY_DIR)
    for ext in ('py', 'pyc')
)

#: 1980-01-01 00:00:00 UTC, the earliest time a zip entry can store.
ZIP_EPOCH = 315532800

_KEY_RE = re.compile(r'^[a-z][a-z0-9_]*$')
_NAMESPACE_RE = re.compile(r'^[a-z][a-z0-9]*$')
_ID_PREFIX_RE = re.compile(r'^[a-z0-9]+(\.[a-z0-9]+)+$')
_VERSION_RE = re.compile(r'^[0-9]+(\.[0-9]+)*([-+][0-9A-Za-z.]+)?$')
_GAME_VERSION_RE = re.compile(r'^[0-9]+(\.[0-9]+)+$')
_CONSTANT_RE = re.compile(r'''^(MOD_ID|__version__)\s*=\s*['"]([^'"]*)['"]''', re.MULTILINE)


class PackagingError(Exception):
    """The sources or the manifest break a packaging rule."""


# --- Manifest --------------------------------------------------------------

@dataclass(frozen=True)
class ModSpec:
    """One mod of the modpack: one .wotmod package."""

    key: str
    package_id: str
    version: str
    name: str
    description: str

    @property
    def wotmod_name(self) -> str:
        return '%s_%s.wotmod' % (self.package_id, self.version)


@dataclass(frozen=True)
class Manifest:
    """The parsed modpack.toml."""

    name: str
    version: str
    namespace: str
    id_prefix: str
    mods: tuple[ModSpec, ...]


def parse_manifest(data: Mapping) -> Manifest:
    """Validate the dict loaded from modpack.toml and turn it into a Manifest."""
    pack = data.get('modpack')
    if not isinstance(pack, Mapping):
        raise PackagingError('modpack.toml: missing [modpack] table')
    name = _required_str(pack, 'name', '[modpack]')
    version = _required_str(pack, 'version', '[modpack]', _VERSION_RE)
    namespace = _required_str(pack, 'namespace', '[modpack]', _NAMESPACE_RE)
    id_prefix = _required_str(pack, 'id_prefix', '[modpack]', _ID_PREFIX_RE)

    mods_table = data.get('mods')
    if not isinstance(mods_table, Mapping) or not mods_table:
        raise PackagingError('modpack.toml: define at least one [mods.<key>] table')
    mods = []
    for key in sorted(mods_table):
        where = '[mods.%s]' % key
        if not _KEY_RE.match(key):
            raise PackagingError('modpack.toml: %s: key must match %s' % (where, _KEY_RE.pattern))
        entry = mods_table[key]
        mods.append(ModSpec(
            key=key,
            package_id='%s.%s' % (id_prefix, key),
            version=_required_str(entry, 'version', where, _VERSION_RE),
            name=_required_str(entry, 'name', where),
            description=_required_str(entry, 'description', where),
        ))
    return Manifest(name, version, namespace, id_prefix, tuple(mods))


def _required_str(table: Mapping, field: str, where: str, pattern: re.Pattern | None = None) -> str:
    value = table.get(field)
    if not isinstance(value, str) or not value.strip():
        raise PackagingError('modpack.toml: %s: "%s" must be a non-empty string' % (where, field))
    if pattern is not None and not pattern.match(value):
        raise PackagingError('modpack.toml: %s: "%s" = %r must match %s'
                             % (where, field, value, pattern.pattern))
    return value


# --- Game install facts ----------------------------------------------------

def parse_game_version(version_xml: str) -> str:
    """Return the version folder name ("2.4.2.1") from the client's version.xml.

    The client writes e.g. ``<version> v.2.4.2.1 #1011 </version>``; the folder
    under res_mods/ and mods/ is the dotted number without "v." and build tag.
    """
    match = re.search(r'<version>\s*v\.?\s*([0-9]+(?:\.[0-9]+)+)', version_xml)
    if not match:
        raise PackagingError('version.xml: no <version> v.X.Y.Z... </version> element found')
    return match.group(1)


def check_game_version(value: str) -> str:
    if not _GAME_VERSION_RE.match(value):
        raise PackagingError('game version %r should look like "2.4.2.1"' % (value,))
    return value


# --- Planning: which source file goes where ---------------------------------

@dataclass(frozen=True)
class PlannedFile:
    """One file of a package: where it comes from and where it goes."""

    source: Path
    #: Path inside the .wotmod, e.g. res/scripts/client/gui/mods/mod_x.pyc
    archive_path: str
    #: True if source is a .py file that must be compiled to .pyc first.
    compile: bool

    @property
    def display_path(self) -> str:
        """Path recorded in compiled code objects and shown in tracebacks.

        The game names its own scripts this way ("scripts/client/gui/...py"),
        and it keeps local checkout paths out of the packages.
        """
        if not self.compile:
            raise ValueError('only compiled files have a display path')
        return self.archive_path[len('res/'):-len('c')]


def plan_python(src_dir: Path, namespace: str) -> list[PlannedFile]:
    """Plan the Python files of one mod (src/<key>/).

    - mod_<namespace>_*.py files at the top go to ENTRY_DIR (the mod loader).
    - <namespace>_* package folders go to PACKAGE_DIR, with all their .py files.
    Anything else is an error, so nothing lands in the client by accident.
    """
    if not src_dir.is_dir():
        raise PackagingError('%s: mod source folder not found' % src_dir)
    entry_re = re.compile(r'^mod_%s_[a-z0-9_]+\.py$' % namespace)
    package_re = re.compile(r'^%s_[a-z0-9_]+$' % namespace)
    plan = []
    for child in sorted(src_dir.iterdir()):
        if _is_ignored(child):
            continue
        if child.is_file():
            if not entry_re.match(child.name):
                raise PackagingError(
                    '%s: top-level files in a mod folder must be entry points named '
                    'mod_%s_*.py; put other modules in a %s_* package'
                    % (child, namespace, namespace))
            plan.append(PlannedFile(child, '%s/%sc' % (ENTRY_DIR, child.name), True))
        elif child.is_dir():
            if not package_re.match(child.name):
                raise PackagingError('%s: package folders must be named %s_*' % (child, namespace))
            plan.extend(_plan_package(child))
    if not any(p.archive_path.startswith(ENTRY_DIR + '/') for p in plan):
        raise PackagingError('%s: no entry point (mod_%s_*.py) found' % (src_dir, namespace))
    return plan


def _plan_package(package_dir: Path) -> list[PlannedFile]:
    plan = []
    for path in sorted(package_dir.rglob('*'), key=lambda p: p.relative_to(package_dir).as_posix()):
        rel = path.relative_to(package_dir.parent)
        if any(_is_ignored(Path(part)) for part in rel.parts) or path.is_dir():
            continue
        if path.suffix != '.py':
            raise PackagingError(
                '%s: only .py files belong in a Python package; put data files in '
                'res/<key>/package/ or res/<key>/configs/' % path)
        for folder in rel.parents:
            if folder != Path('.') and not (package_dir.parent / folder / '__init__.py').is_file():
                raise PackagingError('%s: folder has no __init__.py, Python 2.7 cannot import it'
                                     % (package_dir.parent / folder))
        plan.append(PlannedFile(path, '%s/%sc' % (PACKAGE_DIR, rel.as_posix()), True))
    return plan


def _is_ignored(path: Path) -> bool:
    return path.name == '__pycache__' or path.suffix in ('.pyc', '.pyo')


def plan_verbatim(folder: Path, archive_root: str, pattern: str = '**/*') -> list[PlannedFile]:
    """Plan files copied unchanged from folder to archive_root/ (empty if no folder)."""
    if not folder.is_dir():
        return []
    files = sorted((p for p in folder.glob(pattern) if p.is_file()),
                   key=lambda p: p.relative_to(folder).as_posix())
    return [PlannedFile(p, '%s/%s' % (archive_root, p.relative_to(folder).as_posix()), False)
            for p in files]


def plan_mod(repo: Path, spec: ModSpec, namespace: str) -> list[PlannedFile]:
    """Plan everything that goes into one mod's .wotmod, sorted by archive path."""
    plan = plan_python(repo / 'src' / spec.key, namespace)
    plan += plan_verbatim(repo / 'res' / spec.key / 'package', 'res')
    plan += plan_verbatim(repo / 'ui' / 'gameface' / spec.key,
                          '%s/%s/%s' % (GAMEFACE_MODS_DIR, namespace, spec.key))
    seen = {}
    for item in plan:
        if item.archive_path in FORBIDDEN_PATHS:
            raise PackagingError('%s: would replace the game\'s own %s'
                                 % (item.source, item.archive_path))
        if item.archive_path in seen:
            raise PackagingError('%s and %s both map to %s'
                                 % (seen[item.archive_path], item.source, item.archive_path))
        seen[item.archive_path] = item.source
    return sorted(plan, key=lambda p: p.archive_path)


def check_package_constants(src_dir: Path, spec: ModSpec) -> list[str]:
    """Compare MOD_ID / __version__ in the mod's package __init__.py files with
    the manifest. Returns a list of problems (empty if consistent)."""
    problems = []
    expected = {'MOD_ID': spec.package_id, '__version__': spec.version}
    for init in sorted(src_dir.glob('*/__init__.py')):
        for name, value in _CONSTANT_RE.findall(init.read_text(encoding='utf-8')):
            if value != expected[name]:
                problems.append('%s: %s = %r, but modpack.toml says %r'
                                % (init, name, value, expected[name]))
    return problems


# --- Rendering and writing -------------------------------------------------

#: Takes the planned .py files, returns {archive_path: compiled .pyc bytes}.
CompileFn = Callable[[list[PlannedFile]], Mapping[str, bytes]]


def render_files(plan: Iterable[PlannedFile], compile_fn: CompileFn) -> dict[str, bytes]:
    """Produce the content of every planned file: compiled or copied."""
    plan = list(plan)
    to_compile = [p for p in plan if p.compile]
    compiled = compile_fn(to_compile) if to_compile else {}
    missing = [p.archive_path for p in to_compile if p.archive_path not in compiled]
    if missing:
        raise PackagingError('compiler returned no output for: %s' % ', '.join(missing))
    return {p.archive_path: compiled[p.archive_path] if p.compile else p.source.read_bytes()
            for p in plan}


def meta_xml(spec: ModSpec) -> bytes:
    """The package's meta.xml, as the client and mod managers read it."""
    lines = [
        '<root>',
        '  <id>%s</id>' % escape(spec.package_id),
        '  <version>%s</version>' % escape(spec.version),
        '  <name>%s</name>' % escape(spec.name),
        '  <description>%s</description>' % escape(spec.description),
        '</root>',
        '',
    ]
    return '\n'.join(lines).encode('utf-8')


def zip_date_time(epoch: int) -> tuple[int, int, int, int, int, int]:
    return time.gmtime(max(epoch, ZIP_EPOCH))[:6]


def wotmod_bytes(meta: bytes, files: Mapping[str, bytes], epoch: int = ZIP_EPOCH) -> bytes:
    """Build a .wotmod archive in memory.

    Reproducible: entries in sorted order after meta.xml, all STORED, one entry
    per directory, the same timestamp and attributes on every entry.
    """
    for name in files:
        if not name.startswith('res/') or name.endswith('/') or '\\' in name:
            raise PackagingError('bad archive path %r (must be res/..., forward slashes)' % name)
    date_time = zip_date_time(epoch)
    dirs = {str(parent) + '/'
            for name in files
            for parent in PurePosixPath(name).parents
            if str(parent) != '.'}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_STORED) as archive:
        _add_entry(archive, 'meta.xml', meta, date_time)
        for name in sorted(dirs | set(files)):
            _add_entry(archive, name, b'' if name.endswith('/') else files[name], date_time)
    return buffer.getvalue()


def _add_entry(archive: zipfile.ZipFile, name: str, data: bytes, date_time: tuple) -> None:
    info = zipfile.ZipInfo(name, date_time)
    info.compress_type = zipfile.ZIP_STORED
    info.create_system = 0  # MS-DOS attributes, the same on every build machine
    info.external_attr = 0x10 if name.endswith('/') else 0  # 0x10: MS-DOS directory flag
    archive.writestr(info, data)


def loose_path(archive_path: str, game_version: str) -> str:
    """Where a package file goes when installed unpacked: res/x -> res_mods/<version>/x."""
    if not archive_path.startswith('res/'):
        raise PackagingError('only res/ files can be installed unpacked: %r' % archive_path)
    return 'res_mods/%s/%s' % (game_version, archive_path[len('res/'):])
