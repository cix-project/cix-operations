"""Synthetic selected-environment checks; no third-party package install or runtime claim."""
import hashlib
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
import venv
from pathlib import Path
from unittest.mock import patch

STAGER = Path(__file__).resolve().parents[1] / 'runtime/tools/stage_runtime.py'
spec = importlib.util.spec_from_file_location('stage_runtime_identity_test', STAGER)
stage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stage)


class StagePythonIdentityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.environment = Path(cls.temporary.name) / 'selected'
        venv.EnvBuilder(with_pip=False, symlinks=True).create(cls.environment)
        cls.site = cls.environment / 'lib/python3.12/site-packages'
        for name, version in stage.PACKAGE_VERSIONS.items():
            metadata = cls.site / f'{name.lower()}-{version}.dist-info'
            metadata.mkdir()
            (metadata / 'METADATA').write_text(f'Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n')

    def test_real_selected_interpreter_identity_and_package_origins(self):
        with patch.dict(os.environ, {'PYTHONPATH': '/not-the-selected-environment',
                                     'PYTHONHOME': '/not-a-python-home'}):
            result = stage.selected_python_identity(self.environment)
        identity = result['python']
        self.assertEqual(Path(identity['prefix']), self.environment)
        self.assertNotEqual(Path(identity['prefix']), Path(sys.prefix))
        self.assertEqual(identity['requested_executable'], str(self.environment / 'bin/python3'))
        self.assertEqual(identity['executable_sha256'],
                         hashlib.sha256((self.environment / 'bin/python3').read_bytes()).hexdigest())
        self.assertEqual(identity['version_info'][:2], [3, 12])
        self.assertEqual(result['packages'], stage.PACKAGE_VERSIONS)
        self.assertTrue(all(Path(x['location']).resolve() == self.site.resolve()
                            for x in result['package_origins'].values()))

    def test_different_selected_package_version_is_rejected(self):
        metadata = self.site / 'numpy-2.5.3.dist-info/METADATA'
        original = metadata.read_text()
        try:
            metadata.write_text(original.replace('Version: 2.5.3', 'Version: 0.0.0'))
            with self.assertRaisesRegex(SystemExit, 'package version mismatch: numpy'):
                stage.selected_python_identity(self.environment)
        finally:
            metadata.write_text(original)

    def test_interpreter_from_unselected_prefix_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            fake = Path(directory)
            (fake / 'bin').mkdir()
            (fake / 'bin/python3').symlink_to(Path(sys.executable).resolve())
            with self.assertRaisesRegex(SystemExit, 'prefix does not match'):
                stage.selected_python_identity(fake)

    def probe_response(self):
        probe = {'python': {'executable': str(self.environment / 'bin/python3'),
                           'version': 'selected synthetic version', 'version_info': [3, 12, 3],
                           'prefix': str(self.environment), 'base_prefix': '/host-python',
                           'stdlib': '/host-python/lib/python3.12',
                           'purelib': str(self.site), 'platlib': str(self.site)},
                 'packages': {name: {'version': version, 'location': str(self.site)}
                              for name, version in stage.PACKAGE_VERSIONS.items()}}
        return probe

    def test_wrong_python_version_is_rejected(self):
        response = self.probe_response()
        response['python']['version_info'] = [3, 13, 0]
        with patch.object(stage.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, json.dumps(response))):
            with self.assertRaisesRegex(SystemExit, 'must use Python 3.12'):
                stage.selected_python_identity(self.environment)

    def test_package_origin_outside_selected_environment_is_rejected(self):
        response = self.probe_response()
        response['packages']['numpy']['location'] = '/different/site-packages'
        with patch.object(stage.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, json.dumps(response))):
            with self.assertRaisesRegex(SystemExit, 'outside copied environment: numpy'):
                stage.selected_python_identity(self.environment)

    def test_wrong_copied_site_packages_layout_is_rejected(self):
        response = self.probe_response()
        response['python']['purelib'] = '/different/site-packages'
        with patch.object(stage.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, json.dumps(response))):
            with self.assertRaisesRegex(SystemExit, 'purelib does not match'):
                stage.selected_python_identity(self.environment)

    def test_probe_failure_fails_closed(self):
        with patch.object(stage.subprocess, 'run', side_effect=subprocess.CalledProcessError(1, [])):
            with self.assertRaisesRegex(SystemExit, 'cannot verify selected Python environment'):
                stage.selected_python_identity(self.environment)

    def test_interpreter_change_during_probe_is_rejected(self):
        response = self.probe_response()
        with patch.object(stage.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, json.dumps(response))), \
                patch.object(stage, 'digest', side_effect=['before', 'after']):
            with self.assertRaisesRegex(SystemExit, 'changed during identity probe'):
                stage.selected_python_identity(self.environment)

    def test_stage_receipt_uses_selected_identity_and_copied_digest(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'source'
            (source / 'runtime/cix_runtime').mkdir(parents=True)
            (source / 'runtime/cix_runtime/__init__.py').write_text('# synthetic runtime source\n')
            native = root / 'native'
            native.mkdir()
            for name in ('cix', 'uncix', 'cixcat', 'libcix_native.so'):
                (native / name).write_bytes(b'synthetic native provider')
            paq = root / 'paq'
            paq.mkdir()
            for name in stage.PAQ_NAMES:
                (paq / f'paq8px-{name}').write_bytes(b'synthetic PAQ provider')
            for name in ('numpy', 'numpy.libs', 'imagecodecs', 'imagecodecs.libs'):
                (self.site / name).mkdir(exist_ok=True)
            (self.site / '_brotli.cpython-312-x86_64-linux-gnu.so').write_bytes(b'synthetic extension')
            (self.site / 'brotli.py').write_text('# synthetic package\n')
            destination = root / 'staged'
            argv = ['stage_runtime.py', '--execute', '--destination', str(destination),
                    '--python-environment', str(self.environment), '--native-bin-dir', str(native),
                    '--paq-bin-dir', str(paq)]
            with patch.object(stage, 'ROOT', source), patch.object(sys, 'argv', argv), \
                    patch.object(stage, 'elf_dependencies', return_value={'synthetic_test': True}):
                stage.main()
            receipt = json.loads((destination / 'runtime-stage.json').read_text())
            identity = receipt['external_dependencies']['python']
            self.assertEqual(identity['environment'], str(self.environment))
            self.assertEqual(Path(identity['prefix']), self.environment)
            self.assertEqual(identity['executable_sha256'], receipt['files']['python/bin/python3'])
            self.assertEqual(receipt['external_dependencies']['packages'], stage.PACKAGE_VERSIONS)
            self.assertIn('host-pinned', identity['host_pinned_limitation'])
            self.assertIn('not established', identity['identity_scope'])


class StandaloneManifestTests(unittest.TestCase):
    """Adapter policy checks; real standalone startup is a separate focused probe."""
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / 'standalone'
        self.site = self.root / 'lib/python3.12/site-packages'
        self.site.mkdir(parents=True)
        (self.root / 'bin').mkdir()
        (self.root / 'bin/python3').write_bytes(b'synthetic selected interpreter')
        (self.site / 'package.py').write_text('# pinned package\n')
        self.manifest = self.root / 'ready-to-bind.json'
        self.data = {'schema': 'cix-stable-python-runtime-binding-v1',
                     'status': 'READY_TO_BIND_QUALIFIED_HOST_WITH_EXPLICIT_ENVIRONMENT',
                     'root': str(self.root), 'interpreter': str(self.root / 'bin/python3'),
                     'interpreter_sha256': stage.digest(self.root / 'bin/python3'),
                     'package_versions': stage.PACKAGE_VERSIONS.copy(),
                     'files': {str(p.relative_to(self.root)): {'sha256': stage.digest(p), 'bytes': p.stat().st_size}
                               for p in (self.root / 'bin/python3', self.site / 'package.py')}}
        self.response = {'python': {'executable': str(self.root / 'bin/python3'),
                                   'version': 'synthetic', 'version_info': [3, 12, 3],
                                   'prefix': str(self.root), 'base_prefix': str(self.root),
                                   'stdlib': str(self.root / 'lib/python3.12'),
                                   'purelib': str(self.root / 'local/lib/python3.12/dist-packages'),
                                   'platlib': str(self.root / 'local/lib/python3.12/dist-packages')},
                         'packages': {name: {'version': version, 'location': str(self.site)}
                                      for name, version in stage.PACKAGE_VERSIONS.items()}}
        self.pin()

    def pin(self):
        self.manifest.write_text(json.dumps(self.data))
        self.sha = stage.digest(self.manifest)

    def probe(self, effect=None):
        result = subprocess.CompletedProcess([], 0, json.dumps(self.response))
        with patch.object(stage.subprocess, 'run', side_effect=effect, return_value=result) as run:
            identity = stage.selected_python_identity(self.root, self.manifest, self.sha)
        return identity, run

    def test_explicit_pinned_standalone_layout_uses_selected_isolated_interpreter(self):
        identity, run = self.probe()
        command = run.call_args.args[0]
        self.assertEqual(command[:4], [str(self.root / 'bin/python3'), '-I', '-B', '-c'])
        self.assertIn(repr(str(self.site)), command[-1])
        self.assertEqual(identity['python']['layout'], 'verified-standalone-manifest')
        self.assertEqual(identity['python']['runtime_manifest_sha256'], self.sha)
        self.assertEqual(identity['packages'], stage.PACKAGE_VERSIONS)

    def test_without_manifest_alternate_layout_remains_rejected(self):
        with patch.object(stage.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, json.dumps(self.response))):
            with self.assertRaisesRegex(SystemExit, 'purelib does not match'):
                stage.selected_python_identity(self.root)

    def test_manifest_requires_explicit_digest(self):
        with self.assertRaisesRegex(SystemExit, 'both runtime manifest and SHA256'):
            stage.selected_python_identity(self.root, self.manifest)

    def test_wrong_manifest_pin_is_rejected_before_probe(self):
        self.sha = '0' * 64
        with self.assertRaisesRegex(SystemExit, 'manifest digest mismatch'):
            self.probe()

    def test_package_byte_change_is_rejected(self):
        (self.site / 'package.py').write_text('# changed byte!\n')
        with self.assertRaisesRegex(SystemExit, 'file hash mismatch'):
            self.probe()

    def test_unpinned_package_file_is_rejected(self):
        (self.site / 'extra.py').write_text('# not pinned\n')
        with self.assertRaisesRegex(SystemExit, 'file is not pinned'):
            self.probe()

    def test_manifest_path_traversal_is_rejected(self):
        outside = self.root.parent / 'outside'
        outside.write_bytes(b'outside')
        self.data['files']['../outside'] = {'bytes': 7, 'sha256': stage.digest(outside)}
        self.pin()
        with self.assertRaisesRegex(SystemExit, 'path escapes environment'):
            self.probe()

    def test_matching_hash_symlink_escape_is_rejected(self):
        source = self.site / 'package.py'
        outside = self.root.parent / 'outside'
        outside.write_bytes(source.read_bytes())
        source.unlink()
        source.symlink_to(outside)
        with self.assertRaisesRegex(SystemExit, 'path escapes environment'):
            self.probe()

    def test_outside_reported_layout_is_rejected(self):
        self.response['python']['purelib'] = '/outside/packages'
        with self.assertRaisesRegex(SystemExit, 'purelib is outside'):
            self.probe()

    def test_host_stdlib_substitution_is_rejected(self):
        self.response['python']['stdlib'] = '/usr/lib/python3.12'
        with self.assertRaisesRegex(SystemExit, 'base/stdlib does not match'):
            self.probe()

    def test_wrong_observed_package_origin_is_rejected(self):
        self.response['packages']['numpy']['location'] = '/outside/packages'
        with self.assertRaisesRegex(SystemExit, 'outside copied environment'):
            self.probe()

    def test_source_change_during_probe_is_rejected(self):
        def mutate(*args, **kwargs):
            (self.site / 'package.py').write_text('# changed after validation\n')
            return subprocess.CompletedProcess([], 0, json.dumps(self.response))
        with self.assertRaisesRegex(SystemExit, 'file hash mismatch'):
            self.probe(mutate)

    def stage_standalone(self, corrupt_copy=False):
        for name in ('numpy', 'numpy.libs', 'imagecodecs', 'imagecodecs.libs'):
            (self.site / name).mkdir()
        # These are synthetic package bytes, never represented as working codecs.
        for name, version in stage.PACKAGE_VERSIONS.items():
            metadata = self.site / f'{name.lower()}-{version}.dist-info'
            metadata.mkdir()
            (metadata / 'METADATA').write_text(f'Name: {name}\nVersion: {version}\n')
        for name in ('_brotli.cpython-312-x86_64-linux-gnu.so', 'brotli.py'):
            (self.site / name).write_bytes(b'synthetic package')
        # The extra pinned probe fixture is not a staging package; remove it.
        (self.site / 'package.py').unlink()
        self.data['files'] = {str(p.relative_to(self.root)): {'sha256': stage.digest(p), 'bytes': p.stat().st_size}
                              for p in self.root.rglob('*') if p.is_file() and p != self.manifest}
        self.pin()
        source = self.root.parent / 'source'
        (source / 'runtime/cix_runtime').mkdir(parents=True)
        (source / 'runtime/cix_runtime/__init__.py').write_text('# synthetic source\n')
        providers = self.root.parent / 'providers'
        providers.mkdir()
        for name in ('cix', 'uncix', 'cixcat', 'libcix_native.so', *(f'paq8px-{n}' for n in stage.PAQ_NAMES)):
            (providers / name).write_bytes(b'synthetic provider')
        destination = self.root.parent / 'stage'
        argv = ['stage_runtime.py', '--execute', '--destination', str(destination),
                '--python-environment', str(self.root), '--python-runtime-manifest', str(self.manifest),
                '--python-runtime-manifest-sha256', self.sha,
                '--native-bin-dir', str(providers), '--paq-bin-dir', str(providers)]
        original = stage.copy_file
        def copy(source, target):
            original(source, target)
            if corrupt_copy and target.name == 'brotli.py':
                target.write_bytes(b'changed staged package')
        with patch.object(stage, 'ROOT', source), patch.object(sys, 'argv', argv), \
                patch.object(stage.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, json.dumps(self.response))), \
                patch.object(stage, 'copy_file', side_effect=copy):
            stage.main()
        return json.loads((destination / 'runtime-stage.json').read_text())

    def test_manifest_adapter_stage_preserves_interpreter_package_hashes_and_receipt(self):
        result = self.stage_standalone()
        identity = result['external_dependencies']['python']
        self.assertEqual(identity['runtime_manifest_sha256'], self.sha)
        self.assertEqual(result['files']['python/bin/python3'], self.data['interpreter_sha256'])
        self.assertEqual(result['files']['python/site-packages/brotli.py'],
                         self.data['files']['lib/python3.12/site-packages/brotli.py']['sha256'])

    def test_changed_destination_package_is_rejected(self):
        with self.assertRaisesRegex(SystemExit, 'staged Python package does not match'):
            self.stage_standalone(corrupt_copy=True)


if __name__ == '__main__':
    unittest.main()
