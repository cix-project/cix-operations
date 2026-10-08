import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from cix.external_inputs import resolve_input

class ExternalInputsTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.data = b'synthetic input\0\xff'
        self.path = self.root / 'objects' / 'input'
        self.path.parent.mkdir()
        self.path.write_bytes(self.data)
        self.row = {'kind': 'fixture', 'external_relative': 'objects/input', 'size': len(self.data),
                    'git_blob': hashlib.sha1(b'blob ' + str(len(self.data)).encode() + b'\0' + self.data).hexdigest(),
                    'sha256': hashlib.sha256(self.data).hexdigest()}
        self.manifest = self.root / 'manifest.json'
        self.write_manifest()

    def write_manifest(self):
        self.manifest.write_text(json.dumps({'schema': 'cix-external-inputs-v1', 'inputs': {'sample': self.row}}))

    def resolve(self):
        return resolve_input('sample', root=self.root, manifest=self.manifest)

    def test_exact_input_and_configured_root(self):
        self.assertEqual(self.resolve(), self.path)
        with patch.dict('os.environ', {'CIX_DATA_ROOT': str(self.root)}):
            self.assertEqual(resolve_input('sample', manifest=self.manifest), self.path)

    def test_same_size_modified_input_is_rejected(self):
        self.path.write_bytes(b'x' * len(self.data))
        with self.assertRaisesRegex(ValueError, 'Git blob mismatch'):
            self.resolve()

    def test_size_mismatch_is_rejected(self):
        self.path.write_bytes(b'wrong')
        with self.assertRaisesRegex(ValueError, 'size mismatch'):
            self.resolve()

    def test_declared_sha256_mismatch_is_rejected(self):
        self.row['sha256'] = '0' * 64
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, 'SHA256 mismatch'):
            self.resolve()

    def test_missing_file_does_not_fall_back_to_repository(self):
        self.path.unlink()
        with self.assertRaises(FileNotFoundError):
            self.resolve()

    def test_escape_path_is_rejected(self):
        self.row['external_relative'] = '../outside'
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, 'stay under'):
            self.resolve()

    def test_absolute_member_path_is_rejected(self):
        self.row['external_relative'] = '/tmp/outside'
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, 'stay under'):
            self.resolve()

    def test_relative_data_root_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'must be absolute'):
            resolve_input('sample', root=Path('relative'), manifest=self.manifest)

    def test_verify_cli_uses_configured_root_and_kind(self):
        self.manifest.write_text(json.dumps({'schema': 'cix-external-inputs-v1', 'inputs': {
            'sample': self.row, 'unavailable-corpus': dict(self.row, kind='corpus', external_relative='missing')}}))
        environment = dict(os.environ, CIX_DATA_ROOT=str(self.root))
        result = subprocess.run([sys.executable, '-m', 'cix.external_inputs', 'verify',
                                 '--manifest', str(self.manifest), '--kind', 'fixture'],
                                env=environment, capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(result.stdout), {'verified_inputs': 1, 'kind': 'fixture'})

    def test_unknown_input_is_rejected(self):
        with self.assertRaises(KeyError):
            resolve_input('unknown', root=self.root, manifest=self.manifest)

    def test_file_symlink_escape_is_rejected_even_for_pinned_bytes(self):
        with tempfile.TemporaryDirectory() as outside:
            target = Path(outside) / 'input'
            target.write_bytes(self.data)
            self.path.unlink()
            self.path.symlink_to(target)
            with self.assertRaisesRegex(ValueError, 'resolved data root'):
                self.resolve()

    def test_parent_symlink_escape_is_rejected_even_for_pinned_bytes(self):
        with tempfile.TemporaryDirectory() as outside:
            target = Path(outside) / 'input'
            target.write_bytes(self.data)
            self.path.unlink()
            self.path.parent.rmdir()
            self.path.parent.symlink_to(outside, target_is_directory=True)
            with self.assertRaisesRegex(ValueError, 'resolved data root'):
                self.resolve()

    def test_internal_file_symlink_preserves_digest_verification(self):
        target = self.root / 'retained-input'
        target.write_bytes(self.data)
        self.path.unlink()
        self.path.symlink_to(target)
        self.assertEqual(self.resolve(), target.resolve())
        target.write_bytes(b'x' * len(self.data))
        with self.assertRaisesRegex(ValueError, 'Git blob mismatch'):
            self.resolve()

    def test_internal_parent_symlink_and_configured_root_symlink_are_allowed(self):
        target = self.root / 'retained'
        self.path.parent.rename(target)
        (self.root / 'objects').symlink_to(target, target_is_directory=True)
        with tempfile.TemporaryDirectory() as aliases:
            root_alias = Path(aliases) / 'data'
            root_alias.symlink_to(self.root, target_is_directory=True)
            self.assertEqual(resolve_input('sample', root=root_alias, manifest=self.manifest),
                             (target / 'input').resolve())

if __name__ == '__main__':
    unittest.main()
