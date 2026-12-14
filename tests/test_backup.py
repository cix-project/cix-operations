import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('backup', Path(__file__).resolve().parents[1] / 'tools/backup.py')
b = importlib.util.module_from_spec(spec); spec.loader.exec_module(b)

class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / 'source'; self.root.mkdir()
        (self.root / 'README.md').write_text('CIX\n')
        (self.root / 'AGENTS.md').write_text('Record evidence.\n')
        self.backup = Path(self.tmp.name) / 'backup'
        self.restore = Path(self.tmp.name) / 'restore'

    def test_roundtrip_and_no_overwrite(self):
        archived = self.root / 'docs' / 'archive' / 'receipt.md'
        archived.parent.mkdir(parents=True)
        archived.write_text('Retained evidence.\n')
        b.create(self.root, self.backup); b.restore(self.backup, self.restore)
        self.assertEqual((self.restore/'README.md').read_text(), 'CIX\n')
        self.assertEqual((self.restore/'docs/archive/receipt.md').read_text(), 'Retained evidence.\n')
        self.assertEqual(self.restore.stat().st_mode & 0o777, 0o700)
        with self.assertRaises(ValueError): b.restore(self.backup, self.restore)
        with self.assertRaises(ValueError): b.create(self.root, self.backup)

    def test_tamper_blocks_restore(self):
        b.create(self.root, self.backup)
        (self.backup/'files/README.md').write_text('tampered')
        with self.assertRaises(ValueError): b.restore(self.backup, self.restore)
        self.assertFalse(self.restore.exists())

    def test_path_traversal_and_duplicate_rejected(self):
        for name in ('../escape','/tmp/escape','x/../../escape','x\\escape'):
            with self.assertRaises(ValueError): b.safe_relative(name)
        b.create(self.root, self.backup)
        p=self.backup/'manifest.json'; m=json.loads(p.read_text())
        m['files'].append(m['files'][0]); p.write_text(json.dumps(m))
        with self.assertRaises(ValueError): b.verify(self.backup)

    def test_secret_and_symlink_excluded(self):
        (self.root/'README.md').write_text('-----BEGIN PRIVATE KEY-----')
        with self.assertRaises(ValueError): b.create(self.root, self.backup)
        (self.root/'README.md').unlink()
        (self.root/'README.md').symlink_to(self.root/'AGENTS.md')
        with self.assertRaises(ValueError): b.create(self.root, self.backup)

    def test_extra_file_rejected(self):
        b.create(self.root, self.backup)
        (self.backup/'files/extra.txt').write_text('unlisted')
        with self.assertRaises(ValueError): b.verify(self.backup)

    def test_symlink_backup_root_rejected(self):
        b.create(self.root, self.backup)
        moved = self.backup / 'moved'
        (self.backup / 'files').rename(moved)
        (self.backup / 'files').symlink_to(moved, target_is_directory=True)
        with self.assertRaises(ValueError): b.restore(self.backup, self.restore)
        self.assertFalse(self.restore.exists())

if __name__ == '__main__': unittest.main()
