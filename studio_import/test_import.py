import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from .example import tile, write_example


def invoke(*args):
    return subprocess.run([sys.executable, '-B', '-m', 'studio_import', *map(str, args)],
                          capture_output=True, cwd=Path(__file__).resolve().parents[1], timeout=15)


class LocalImportTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory(prefix='synthetic-photoimport-')
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)

    def run_ok(self, *args):
        result = invoke('--correction-ms', '0', *args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn(str(self.root).encode(), result.stderr + result.stdout)
        self.assertNotIn(b'.jpg', result.stderr + result.stdout)
        return json.loads(result.stdout), result.stderr.decode()

    def test_original_subseconds_offsets_and_sequence(self):
        for i, (fraction, offset) in enumerate([('201', '+05:30'), ('20098', None), ('20011', '+05:30'), ('20011', '+05:30')]):
            (self.root / f'{i}.jpg').write_bytes(tile(fraction=fraction, offset=offset, blue=i == 3, endian='>'))
        rows, diagnostics = self.run_ok('--timezone=+05:30', self.root)
        self.assertEqual([(r['id'], r['time_ms']) for r in rows], [
            ('synthetic-003', 1200), ('synthetic-004', 1200), ('synthetic-002', 1200), ('synthetic-001', 1201)])
        self.assertIn('same_millisecond', diagnostics)
        result = invoke('--correction-ms', '-100', '--timezone=+00:00', self.root)
        self.assertEqual(json.loads(result.stdout)[0]['time_ms'], 1100)  # EXIF offset takes precedence

    def test_missing_coarse_invalid_or_unreadable_stays_held(self):
        for i, data in enumerate([tile(date=None), tile(fraction=None), tile(fraction='20'), tile(offset=None),
                                  tile(offset='-88:00'), tile(date='2020:02:30 01:02:03'), b'not a jpeg',
                                  tile(offset='bogus'), tile(fraction='1e5'), tile()[:40]]):
            (self.root / f'{i}.jpg').write_bytes(data)
        rows, diagnostics = self.run_ok(self.root)
        self.assertEqual([row['time_ms'] for row in rows], [None] * 10)
        for reason in ('missing_original', 'coarse_time', 'missing_timezone', 'invalid_metadata', 'invalid_jpeg'):
            self.assertIn(reason, diagnostics)
        rows, _ = self.run_ok('--timezone=+05:30', self.root)
        self.assertEqual([r['time_ms'] for r in rows if r['time_ms'] is not None], [1200])

    def test_duplicate_bytes_and_colliding_names_hold_every_member(self):
        other = self.root / 'second'
        other.mkdir()
        (self.root / 'private-a.jpg').write_bytes(tile())
        (other / 'PRIVATE-A.jpg').write_bytes(tile(blue=True))
        (other / 'unrelated.jpg').write_bytes(tile())
        rows, diagnostics = self.run_ok(self.root, other)
        self.assertEqual([r['time_ms'] for r in rows], [None] * 3)
        self.assertEqual(diagnostics.count('duplicate_content'), 2)
        self.assertEqual(diagnostics.count('ambiguous_filename'), 2)
        self.assertNotIn('private', diagnostics.lower())

    def test_exif_unknown_offset_placeholder_needs_operator_offset(self):
        (self.root / 'unknown.jpg').write_bytes(tile(offset='   :  '))
        rows, notes = self.run_ok(self.root)
        self.assertIsNone(rows[0]['time_ms'])
        self.assertIn('missing_timezone', notes)
        rows, _ = self.run_ok('--timezone=+05:30', self.root)
        self.assertEqual(rows[0]['time_ms'], 1200)

    def test_require_explicit_correction_local_folders_and_ui_bounds(self):
        write_example(self.root)
        for args in [(self.root,), ('--correction-ms', '0', '--timezone=bogus', self.root),
                     ('--correction-ms', '0', self.root / 'sensitive'), ('--correction-ms', '0', '//remote/sensitive')]:
            result = invoke(*args)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, b'')
            self.assertIn(b'Synthetic', result.stderr)
            self.assertNotIn(b'sensitive', result.stderr)
        for i in range(297):
            (self.root / f'limit{i}.jpg').touch()
        result = invoke('--correction-ms', '0', self.root)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b'')
        self.assertNotIn(str(self.root).encode(), result.stderr)
