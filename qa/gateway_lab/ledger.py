"""Private fixture ledger. No Django imports, real orders or receipts."""
import os
import re
import sqlite3
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MAGIC = 0x51414C42  # QALB; schema marker, not authentication


def scratch():
    # This project's Windows Hermes scratch, not a caller-supplied DB or temp path.
    path = Path.home() / 'AppData/Local/hermes/cache/scratch'
    if not path.is_dir() or path.resolve() != path or path.is_relative_to(ROOT):
        raise ValueError('Expected Hermes scratch directory')
    return path


def open_lab(run=None):
    base = scratch()
    if run is None:
        directory = Path(tempfile.mkdtemp(prefix='gateway-lab-', dir=base))
    elif isinstance(run, str) and re.fullmatch(r'gateway-lab-[a-z0-9_]{8}', run):
        directory = base / run
    else:
        raise ValueError('Not a lab run')
    path = directory / 'lab.sqlite3'
    if path.resolve() != path or not directory.is_dir():
        raise ValueError('Not an isolated ledger')
    if run is None:
        with path.open('xb'):
            pass
    # Refuse foreign files and aliases before SQLite can perform journal recovery.
    if (not path.is_file() or path.stat().st_nlink != 1 or path.samefile(ROOT / 'db.sqlite3')
            or any(item.name not in {'lab.sqlite3', 'report.json'} for item in directory.iterdir())):
        raise ValueError('Not an isolated ledger')
    db = sqlite3.connect(path.as_uri() + '?mode=rw', uri=True)
    try:
        db.execute('PRAGMA foreign_keys=ON')
        if run is None:
            db.executescript(f'''
                BEGIN;
                PRAGMA application_id={MAGIC};
                CREATE TABLE intents(payment TEXT PRIMARY KEY, order_id TEXT UNIQUE NOT NULL,
                    school TEXT NOT NULL, amount INTEGER NOT NULL, currency TEXT NOT NULL);
                INSERT INTO intents VALUES ('pay-a','order-a','school-a',4500,'INR'),
                                          ('pay-b','order-b','school-b',4500,'INR');
                CREATE TABLE events(event TEXT PRIMARY KEY, digest TEXT NOT NULL,
                    payment TEXT NOT NULL REFERENCES intents, kind TEXT NOT NULL, occurred INTEGER NOT NULL);
                CREATE TABLE credits(payment TEXT PRIMARY KEY REFERENCES intents,
                    event TEXT UNIQUE NOT NULL REFERENCES events, amount INTEGER NOT NULL);
                COMMIT;
            ''')
        if db.execute('PRAGMA application_id').fetchone() != (MAGIC,):
            raise ValueError('Not a QA database')
        if not os.path.samefile(db.execute('PRAGMA database_list').fetchone()[2], path):
            raise ValueError('Unexpected SQLite path')
    except BaseException:
        db.close()
        raise
    return directory, db


def record(db, e, digest):
    """One transaction per authenticated event; credit grain = one payment."""
    with db:
        db.execute('BEGIN IMMEDIATE')
        prior = db.execute('SELECT digest FROM events WHERE event=?', (e['event'],)).fetchone()
        if prior:
            return (200, 'duplicate_event') if prior == (digest,) else (409, 'event_conflict')
        intent = db.execute('SELECT order_id,school,amount,currency FROM intents WHERE payment=?',
                            (e['payment'],)).fetchone()
        if intent != (e['order'], e['school'], e['amount'], e['currency']):
            return 409, 'binding_mismatch'
        db.execute('INSERT INTO events VALUES (?,?,?,?,?)',
                   (e['event'], digest, e['payment'], e['kind'], e['occurred']))
        if e['kind'] != 'captured':
            return 200, 'observed'
        inserted = db.execute('INSERT INTO credits VALUES (?,?,?) ON CONFLICT(payment) DO NOTHING',
                              (e['payment'], e['event'], intent[2])).rowcount
        return 200, 'credited' if inserted else 'already_credited'
