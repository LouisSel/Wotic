"""Tests of tools/wotmod.py, the .wotmod packaging library (Python 3 only)."""
import io
import json
import tempfile
import tomllib
import unittest
import zipfile
from pathlib import Path

import wotmod

REPO = Path(__file__).resolve().parents[2]
SPEC = wotmod.ModSpec(key='demo', package_id='com.example.demo', version='1.2.3',
                      name='Demo & Co', description='A <test> mod')


def fake_compiler(planned):
    """Stands in for the Python 2.7 compiler: tags the source bytes."""
    return {p.archive_path: b'PYC:' + p.source.read_bytes() for p in planned}


def write_files(root, files):
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')


class ManifestTest(unittest.TestCase):

    def test_repository_manifest_is_valid(self):
        with (REPO / 'modpack.toml').open('rb') as handle:
            manifest = wotmod.parse_manifest(tomllib.load(handle))
        self.assertEqual(manifest.namespace, 'wotic')
        self.assertIn('equipment', [m.key for m in manifest.mods])
        equipment = next(m for m in manifest.mods if m.key == 'equipment')
        self.assertEqual(equipment.package_id, manifest.id_prefix + '.equipment')
        self.assertEqual(equipment.wotmod_name,
                         '%s_%s.wotmod' % (equipment.package_id, equipment.version))

    def test_package_constants_match_manifest(self):
        with (REPO / 'modpack.toml').open('rb') as handle:
            manifest = wotmod.parse_manifest(tomllib.load(handle))
        for spec in manifest.mods:
            self.assertEqual(wotmod.check_package_constants(REPO / 'src' / spec.key, spec), [])

    def test_rejects_invalid_manifests(self):
        good_pack = {'name': 'X', 'version': '1.0.0', 'namespace': 'x', 'id_prefix': 'com.x'}
        good_mod = {'name': 'M', 'version': '1.0.0', 'description': 'd'}
        wotmod.parse_manifest({'modpack': good_pack, 'mods': {'m': good_mod}})
        bad_cases = [
            {'mods': {'m': good_mod}},
            {'modpack': good_pack, 'mods': {}},
            {'modpack': good_pack, 'mods': {'Bad-Key': good_mod}},
            {'modpack': good_pack, 'mods': {'m': dict(good_mod, version='')}},
            {'modpack': dict(good_pack, id_prefix='nodots'), 'mods': {'m': good_mod}},
        ]
        for case in bad_cases:
            with self.subTest(case=case):
                self.assertRaises(wotmod.PackagingError, wotmod.parse_manifest, case)


class GameVersionTest(unittest.TestCase):

    def test_parses_client_version_xml(self):
        text = '<version.xml>\n\t<version> v.2.4.2.1 #1011 </version>\n</version.xml>'
        self.assertEqual(wotmod.parse_game_version(text), '2.4.2.1')

    def test_rejects_unexpected_input(self):
        self.assertRaises(wotmod.PackagingError, wotmod.parse_game_version, '<root/>')
        self.assertRaises(wotmod.PackagingError, wotmod.check_game_version, 'v2.4')
        self.assertEqual(wotmod.check_game_version('2.4.2.1'), '2.4.2.1')


class PlanningTest(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        self.src = self.repo / 'src' / 'demo'
        write_files(self.src, {
            'mod_wotic_demo.py': 'x = 1\n',
            'wotic_demo/__init__.py': '',
            'wotic_demo/sub/__init__.py': '',
            'wotic_demo/sub/model.py': 'y = 2\n',
        })
        (self.src / 'wotic_demo' / '__pycache__').mkdir()
        (self.src / 'wotic_demo' / '__pycache__' / 'stale.pyc').write_bytes(b'old')
        (self.src / 'wotic_demo' / 'leftover.pyc').write_bytes(b'old')

    def tearDown(self):
        self._tmp.cleanup()

    def test_maps_entry_points_and_packages(self):
        plan = wotmod.plan_mod(self.repo, SPEC, 'wotic')
        self.assertEqual([p.archive_path for p in plan], [
            'res/scripts/client/gui/mods/mod_wotic_demo.pyc',
            'res/scripts/client/gui/wotic_demo/__init__.pyc',
            'res/scripts/client/gui/wotic_demo/sub/__init__.pyc',
            'res/scripts/client/gui/wotic_demo/sub/model.pyc',
        ])
        self.assertTrue(all(p.compile for p in plan))
        self.assertEqual(plan[0].display_path, 'scripts/client/gui/mods/mod_wotic_demo.py')

    def test_includes_resources_and_gameface_files(self):
        write_files(self.repo / 'res' / 'demo' / 'package', {'text/demo.txt': 'hi'})
        write_files(self.repo / 'ui' / 'gameface' / 'demo', {'Demo.js': 'js', 'img/x.png': ''})
        paths = {p.archive_path: p.compile for p in wotmod.plan_mod(self.repo, SPEC, 'wotic')}
        self.assertIs(paths['res/text/demo.txt'], False)
        self.assertIs(paths['res/gui/gameface/mods/wotic/demo/Demo.js'], False)
        self.assertIs(paths['res/gui/gameface/mods/wotic/demo/img/x.png'], False)

    def test_rejects_files_outside_the_conventions(self):
        cases = {
            'top-level module': {'helpers.py': ''},
            'package without prefix': {'other/__init__.py': ''},
            'data file in package': {'wotic_demo/data.json': '{}'},
            'subfolder without __init__': {'wotic_demo/loose/thing.py': ''},
        }
        for label, files in cases.items():
            with self.subTest(label), tempfile.TemporaryDirectory() as tmp:
                src = Path(tmp) / 'src' / 'demo'
                write_files(src, {'mod_wotic_demo.py': '', 'wotic_demo/__init__.py': '', **files})
                self.assertRaises(wotmod.PackagingError, wotmod.plan_mod, Path(tmp), SPEC, 'wotic')

    def test_requires_an_entry_point(self):
        (self.src / 'mod_wotic_demo.py').unlink()
        self.assertRaises(wotmod.PackagingError, wotmod.plan_mod, self.repo, SPEC, 'wotic')

    def test_never_replaces_game_modules_or_maps_twice(self):
        for relative in ('scripts/client/gui/mods/__init__.pyc',
                         'scripts/client/gui/mods/mod_wotic_demo.pyc'):
            with self.subTest(relative), tempfile.TemporaryDirectory() as tmp:
                repo = Path(tmp)
                write_files(repo / 'src' / 'demo', {'mod_wotic_demo.py': ''})
                write_files(repo / 'res' / 'demo' / 'package', {relative: ''})
                self.assertRaises(wotmod.PackagingError, wotmod.plan_mod, repo, SPEC, 'wotic')

    def test_repository_equipment_mod_plan(self):
        spec = wotmod.ModSpec('equipment', 'com.wotic.equipment', '0.1.0', 'n', 'd')
        paths = [p.archive_path for p in wotmod.plan_mod(REPO, spec, 'wotic')]
        self.assertIn('res/scripts/client/gui/mods/mod_wotic_equipment.pyc', paths)
        self.assertIn('res/scripts/client/gui/wotic_equipment/slots.pyc', paths)
        self.assertIn('res/gui/gen_resources/com.wotic.equipment.json', paths)
        for name in ('EquipmentTransfer.html', 'EquipmentTransfer.js', 'EquipmentTransfer.css'):
            self.assertIn('res/gui/gameface/mods/wotic/equipment/' + name, paths)

    def test_gameface_declaration_matches_the_python_side(self):
        """The layout id and page path in gen_resources must match setup_ui.py."""
        declared = json.loads((REPO / 'res' / 'equipment' / 'package' / 'gui' / 'gen_resources'
                               / 'com.wotic.equipment.json').read_text(encoding='utf-8'))
        setup_ui = (REPO / 'src' / 'equipment' / 'wotic_equipment' / 'setup_ui.py').read_text(
            encoding='utf-8')
        self.assertEqual(declared[0]['id'], 'R.mods.wotic.equipment.views.EquipmentTransfer')
        self.assertIn('R.mods.wotic.equipment.views.EquipmentTransfer()', setup_ui)
        page = declared[0]['path'].replace('coui://gui/gameface/mods/wotic/equipment/', '')
        self.assertTrue((REPO / 'ui' / 'gameface' / 'equipment' / page).is_file())
        self.assertIn("coui://gui/gameface/mods/wotic/equipment/", setup_ui)
        script = (REPO / 'ui' / 'gameface' / 'equipment' / 'EquipmentTransfer.js').read_text(
            encoding='utf-8')
        self.assertIn('"WoticEquipmentTransfer"', script)
        self.assertIn("FEATURE = 'WoticEquipmentTransfer'", setup_ui)


class ArchiveTest(unittest.TestCase):

    FILES = {
        'res/scripts/client/gui/mods/mod_wotic_demo.pyc': b'entry',
        'res/scripts/client/gui/wotic_demo/__init__.pyc': b'pkg',
        'res/gui/gameface/mods/wotic/demo/Demo.js': b'js',
    }

    def test_layout_matches_the_client_format(self):
        data = wotmod.wotmod_bytes(wotmod.meta_xml(SPEC), self.FILES)
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            infos = archive.infolist()
            names = [i.filename for i in infos]
            self.assertEqual(names[0], 'meta.xml')
            self.assertEqual({i.compress_type for i in infos}, {zipfile.ZIP_STORED})
            for directory in ('res/', 'res/scripts/', 'res/scripts/client/gui/mods/',
                              'res/gui/gameface/mods/wotic/demo/'):
                self.assertIn(directory, names)
            self.assertEqual(archive.read('res/gui/gameface/mods/wotic/demo/Demo.js'), b'js')
            self.assertEqual(len(names), len(set(names)))

    def test_is_reproducible(self):
        first = wotmod.wotmod_bytes(wotmod.meta_xml(SPEC), self.FILES)
        second = wotmod.wotmod_bytes(wotmod.meta_xml(SPEC), dict(reversed(self.FILES.items())))
        self.assertEqual(first, second)
        later = wotmod.wotmod_bytes(wotmod.meta_xml(SPEC), self.FILES, epoch=1700000000)
        self.assertNotEqual(first, later)

    def test_rejects_paths_outside_res(self):
        for name in ('scripts/x.pyc', 'res\\x.pyc', 'res/dir/'):
            with self.subTest(name):
                self.assertRaises(wotmod.PackagingError, wotmod.wotmod_bytes, b'', {name: b''})

    def test_meta_xml_is_escaped(self):
        meta = wotmod.meta_xml(SPEC).decode('utf-8')
        self.assertIn('<id>com.example.demo</id>', meta)
        self.assertIn('<version>1.2.3</version>', meta)
        self.assertIn('<name>Demo &amp; Co</name>', meta)
        self.assertIn('<description>A &lt;test&gt; mod</description>', meta)

    def test_render_uses_compiler_for_python_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'a.py'
            source.write_bytes(b'x = 1')
            asset = Path(tmp) / 'b.txt'
            asset.write_bytes(b'raw')
            plan = [wotmod.PlannedFile(source, 'res/scripts/client/gui/mods/mod_a.pyc', True),
                    wotmod.PlannedFile(asset, 'res/text/b.txt', False)]
            files = wotmod.render_files(plan, fake_compiler)
            self.assertEqual(files['res/scripts/client/gui/mods/mod_a.pyc'], b'PYC:x = 1')
            self.assertEqual(files['res/text/b.txt'], b'raw')
            self.assertRaises(wotmod.PackagingError, wotmod.render_files, plan, lambda p: {})

    def test_loose_path(self):
        self.assertEqual(wotmod.loose_path('res/scripts/client/gui/mods/mod_a.pyc', '2.4.2.1'),
                         'res_mods/2.4.2.1/scripts/client/gui/mods/mod_a.pyc')


if __name__ == '__main__':
    unittest.main()
