"""Run the opt-in signed notification rehearsal and retain local evidence."""
import hashlib
import json
import secrets
import sqlite3
import sys
import time
from contextlib import closing

from . import ledger
from .sender import Server, notice


def demo_digest():
    demo = ledger.ROOT / 'db.sqlite3'
    if any(demo.with_name(demo.name + suffix).exists() for suffix in ('-wal', '-shm', '-journal')):
        raise RuntimeError('Demo DB has sidecar files; cannot establish an idle baseline')
    with demo.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def main():
    if sys.argv[1:] != ['--enable-test-only']:
        raise SystemExit('Test-only rehearsal disabled. Pass --enable-test-only to run it.')
    before = demo_digest()
    key = secrets.token_bytes(32)
    results = []
    def check(label, actual, expected):
        if actual != expected:
            raise RuntimeError(f'Failed rehearsal check: {label} ({actual!r})')
        results.append({'check': label, 'http': actual[0], 'result': actual[1]})

    with closing(Server(key)) as first:
        run = first.run
        first_pid = first.proc.pid
        signed = first.sign(notice(occurred=int(time.time())-86400))
        check('day-old capture, fresh delivery', first.deliver(*signed), (200, 'credited'))
    with closing(Server(key, run)) as second:
        second_pid = second.proc.pid
        check('same signed bytes after receiver restart', second.deliver(*signed), (200, 'duplicate_event'))
        check('new event ID for same capture', second.post(notice(event='notice-2')), (200, 'already_credited'))
        check('late prior authorization', second.post(notice(event='auth', kind='authorized')), (200, 'observed'))
        check('event ID content conflict', second.post(notice(kind='authorized')), (409, 'event_conflict'))
        for label, field in [('wrong amount', {'amount': 4501}), ('wrong school', {'school': 'school-b'}),
                             ('wrong order', {'order': 'order-b'}), ('wrong currency', {'currency': 'USD'})]:
            check(label, second.post(notice(event='invalid', **field)), (409, 'binding_mismatch'))
        body, headers = second.sign(notice(event='invalid'))
        check('bad signature', second.deliver(body, {**headers, 'X-Lab-Signature': '0'*64}), (401, 'unauthenticated'))
    directory = ledger.scratch() / run
    path = directory / 'lab.sqlite3'
    if path.samefile(ledger.ROOT / 'db.sqlite3'):
        raise RuntimeError('Ledger not isolated')
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        credits = db.execute('SELECT payment, order_id, school, credits.amount, currency FROM credits JOIN intents USING(payment)').fetchall()
        events = db.execute('SELECT count(*) FROM events').fetchone()[0]
        tables = [r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
        integrity = db.execute('PRAGMA integrity_check').fetchone()[0]
        fk_issues = db.execute('PRAGMA foreign_key_check').fetchall()
    after = demo_digest()
    if (credits != [('pay-a', 'order-a', 'school-a', 4500, 'INR')] or events != 3
            or tables != ['credits', 'events', 'intents'] or before != after or integrity != 'ok' or fk_issues):
        raise RuntimeError('Persisted ledger or demo-file reconciliation failed')
    report = dict(mode='test-only simulated sender', checks=results, processes=[first_pid, second_pid],
                  demo_sha256_before=before, demo_sha256_after=after, isolated_ledger=str(path),
                  events=events, tables=tables, integrity=integrity, foreign_key_violations=len(fk_issues),
                  credits=[dict(zip(('payment','order','school','minor_units','currency'), row)) for row in credits])
    evidence = directory / 'report.json'
    with evidence.open('x', encoding='utf-8') as f:
        json.dump(report, f, indent=2)
    print(f'{len(results)} HTTP checks passed; {events} accepted events, 1 synthetic credit (4500 INR minor units).')
    print(evidence)


if __name__ == '__main__':
    main()
