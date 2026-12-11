"""Emit a synthetic JSON manifest on stdout and path-free diagnostics on stderr."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import stat
import sys

from .exif import Held, capture_time, offset_minutes


class BatchError(ValueError):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):  # argparse's default includes raw user input.
        self.exit(2, 'Synthetic rehearsal: invalid arguments. See --help.\n')


def plain(info):
    return not (stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def local_folder(raw):
    if raw.replace('\\', '/').startswith('//'):
        raise BatchError('local folders only')
    path = Path(raw).absolute()
    if os.name == 'nt':
        import ctypes
        # Reject UNC/device paths, alternate data streams and remote mapped drives.
        if (not path.drive or len(path.drive) != 2 or ':' in str(path)[2:] or
                ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 6)):
            raise BatchError('local folders only')
    for parent in (*reversed(path.parents), path):
        if not plain(parent.lstat()):
            raise BatchError('linked folders not supported')
    return path


def scan(folders, fallback, correction, observe=None):
    if fallback is not None:
        offset_minutes(fallback)
    if len(folders) > 32:
        raise BatchError('too many folders')
    paths = []
    for folder in folders:
        group = []
        with os.scandir(local_folder(folder)) as entries:
            for i, item in enumerate(entries):
                if i >= 4096:
                    raise BatchError('folder entry limit exceeded')
                if item.name.lower().endswith(('.jpg', '.jpeg')):
                    group.append(Path(item.path))
                    if len(paths) + len(group) > 300:
                        raise BatchError('limit is 300 JPEGs per rehearsal')
        paths.extend(sorted(group, key=lambda p: (p.name.casefold(), p.name)))
    if not paths:
        raise BatchError('no rehearsal JPEGs found')

    names = Counter(p.name.casefold() for p in paths)
    counts = Counter()
    records = []
    total = 0
    for index, path in enumerate(paths, 1):
        key = f'synthetic-{index:03d}'
        reasons = ['ambiguous_filename'] if names[path.name.casefold()] > 1 else []
        digest = when = None
        try:
            info = path.lstat()
            if not plain(info) or not stat.S_ISREG(info.st_mode) or info.st_nlink > 1:
                raise Held('not_plain_file')
            if info.st_size > 32 * 1024**2:
                raise Held('file_too_large')
            total += info.st_size
            if total > 512 * 1024**2:
                raise BatchError('batch byte limit exceeded')
            with path.open('rb') as stream:
                data = stream.read(info.st_size + 1)
            if len(data) != info.st_size:
                raise BatchError('input changed during scan')
            digest = hashlib.sha256(data).digest()
            counts[digest] += 1
            when = capture_time(data, fallback, correction)
            if observe is not None and not reasons:
                observe(key, data)
        except Held as exc:
            reasons.append(str(exc))
        except OSError:
            reasons.append('unreadable')
        records.append((key, digest, when, reasons))

    rows, notes = [], []
    for key, digest, when, reasons in records:
        if counts[digest] > 1:
            reasons.append('duplicate_content')
        if reasons:
            notes.append((key, ','.join(reasons)))
            when = None
        rows.append((key, when))
    # Stable input order for exact ties. Never create artificial milliseconds.
    rows.sort(key=lambda r: (r[1] is None, r[1]))
    ticks = Counter(when[0] for _, when in rows if when)
    notes.extend((key, 'same_millisecond') for key, when in rows if when and ticks[when[0]] > 1)
    return [{'id': key, 'time_ms': when[0] if when else None} for key, when in rows], notes


def main():
    parser = Parser(prog='studio_import', description='Synthetic rehearsal only. Local JPEGs from ONE authorized camera clock segment.')
    parser.add_argument('folders', nargs='+', help='local, nonrecursive folders in source order')
    parser.add_argument('--timezone', metavar='±HH:MM', help='known fixed offset only for missing EXIF offset')
    parser.add_argument('--correction-ms', required=True, type=int, help='measured tablet UTC minus camera UTC; explicitly use 0 if synchronized')
    args = parser.parse_args()
    try:
        rows, notes = scan(args.folders, args.timezone, args.correction_ms)
    except (OSError, BatchError, Held) as exc:
        print('Synthetic rehearsal:', 'folder unavailable' if isinstance(exc, OSError) else str(exc), file=sys.stderr)
        return 2
    for key, reason in notes:
        print('Synthetic rehearsal:', key, reason, file=sys.stderr)
    print(json.dumps(rows, separators=(',', ':')))
    return 0


if __name__ == '__main__':
    sys.exit(main())
