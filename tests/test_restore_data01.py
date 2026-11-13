"""A corrupt download or existing file must not become a published deliverable."""
import gzip
import hashlib
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from restore_data01 import restore


class RestoreTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.target = self.root / 'states.jsonl'
        self.archive = self.root / 'states.jsonl.gz'
        self.raw = b'{"frame":0}\n{"frame":1}\n'
        self.archive.write_bytes(gzip.compress(self.raw, mtime=0))
        self.expected = {'bytes': len(self.raw), 'sha256': hashlib.sha256(self.raw).hexdigest()}

    def test_restored_bytes_match_and_repeat_preserves_existing_file(self):
        restore(self.archive, self.target, self.expected)
        self.assertEqual(self.target.read_bytes(), self.raw)
        before = self.target.stat().st_mtime_ns
        restore(self.archive, self.target, self.expected)
        self.assertEqual(self.target.stat().st_mtime_ns, before)

    def test_wrong_decompressed_data_never_reaches_target(self):
        self.archive.write_bytes(gzip.compress(b'wrong data', mtime=0))
        with self.assertRaisesRegex(ValueError, 'mismatch'):
            restore(self.archive, self.target, self.expected)
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.root.glob('.data01-*')), [])

    def test_corrupt_archive_never_leaves_partial_target(self):
        self.archive.write_bytes(self.archive.read_bytes()[:-8])
        with self.assertRaises(EOFError):
            restore(self.archive, self.target, self.expected)
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.root.glob('.data01-*')), [])

    def test_changed_existing_file_is_never_overwritten(self):
        self.target.write_bytes(b'local edit')
        with self.assertRaisesRegex(ValueError, 'mismatch'):
            restore(self.archive, self.target, self.expected)
        self.assertEqual(self.target.read_bytes(), b'local edit')


if __name__ == '__main__':
    unittest.main()
