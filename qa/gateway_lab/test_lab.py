"""Executable acceptance tests for the synthetic loopback receiver."""
import json
import secrets
import shutil
import sqlite3
import time
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SERVER = [sys.executable, '-B', '-m', 'qa.gateway_lab.receiver']


class Startup(unittest.TestCase):
    def test_disabled_by_default(self):
        result = subprocess.run(SERVER, cwd=ROOT, capture_output=True, input=b'', timeout=5)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b'')
        self.assertEqual(result.stderr.strip(), b'Test-only receiver disabled.')

    def test_opt_in_requires_a_valid_secret_and_safe_run(self):
        for config in ({}, {'key': 'bad', 'run': None},
                       {'key': secrets.token_hex(32), 'run': str(ROOT / 'db.sqlite3')}):
            with self.subTest(configured='key' in config):
                p = subprocess.run(SERVER + ['--enable-test-only'], cwd=ROOT, timeout=5,
                                   input=json.dumps(config).encode(), capture_output=True)
                self.assertNotEqual(p.returncode, 0)
                self.assertFalse(p.stdout)
                self.assertEqual(p.stderr.strip(), b'Invalid test-only startup configuration.')


class Notices(unittest.TestCase):
    def setUp(self):
        from . import sender, ledger
        self.sender = sender
        self.key = secrets.token_bytes(32)
        self.server = sender.Server(self.key)
        self.run_dir = ledger.scratch() / self.server.run
        self.addCleanup(shutil.rmtree, self.run_dir)
        self.addCleanup(lambda: self.server.close())
        self.db = self.run_dir / 'lab.sqlite3'
        self.assertFalse(self.db.samefile(ROOT / 'db.sqlite3'))

    def rows(self, sql):
        from contextlib import closing
        with closing(sqlite3.connect(self.db.as_uri() + '?mode=ro', uri=True)) as db:
            return db.execute(sql).fetchall()

    def send(self, status, result, **changes):
        reply = self.server.post(self.sender.notice(**changes))
        self.assertEqual(reply, (status, result))

    def counts(self, events, credits):
        self.assertEqual(self.rows('SELECT count(*) FROM events'), [(events,)])
        self.assertEqual(self.rows('SELECT count(*), coalesce(sum(amount),0) FROM credits'),
                         [(credits, credits * 4500)])

    def test_exact_signed_bytes_replayed_after_restart(self):
        msg = self.server.sign(self.sender.notice())
        self.assertEqual(self.server.deliver(*msg), (200, 'credited'))
        run = self.server.run
        self.server.close()
        self.server = self.sender.Server(self.key, run)
        self.assertEqual(self.server.deliver(*msg), (200, 'duplicate_event'))
        self.counts(1, 1)

    def test_distinct_event_ids_same_payment(self):
        self.send(200, 'credited')
        self.send(200, 'already_credited', event='notice-2')
        self.counts(2, 1)

    def test_event_id_cannot_change_meaning(self):
        self.send(200, 'observed', kind='authorized')
        self.send(409, 'event_conflict')
        self.counts(1, 0)

    def test_late_authorization_after_capture(self):
        self.send(200, 'credited')
        self.send(200, 'observed', event='late-auth', kind='authorized', occurred=1)
        self.counts(2, 1)

    def test_delayed_capture_after_authorization(self):
        self.send(200, 'observed', event='auth', kind='authorized', occurred=1)
        self.counts(1, 0)
        self.send(200, 'credited', occurred=2)
        self.counts(2, 1)

    def test_mismatches_never_consume_event_or_credit(self):
        for change in ({'amount': 4499}, {'currency': 'USD'}, {'order': 'missing'},
                       {'school': 'school-b'}, {'order': 'order-b', 'school': 'school-b'},
                       {'payment': 'pay-b'}):
            with self.subTest(change=change):
                self.send(409, 'binding_mismatch', **change)
                self.counts(0, 0)
        self.send(200, 'credited')

    def test_credits_join_to_the_correct_orders_and_schools_only(self):
        self.send(200, 'credited')
        self.send(200, 'credited', event='notice-b', payment='pay-b', order='order-b', school='school-b')
        self.assertEqual(self.rows('SELECT payment, order_id, school FROM credits JOIN intents USING(payment) ORDER BY payment'),
                         [('pay-a', 'order-a', 'school-a'), ('pay-b', 'order-b', 'school-b')])
        self.counts(2, 2)
        self.assertEqual(self.rows("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"),
                         [('credits',), ('events',), ('intents',)])

    def test_tamper_missing_bad_signatures_and_stale_deliveries(self):
        body, headers = self.server.sign(self.sender.notice())
        sig = 'X-Lab-Signature'
        for sent, hdr in ((body + b' ', headers), (body, {}), (body, {**headers, sig: '0'*64}),
                          self.server.sign(self.sender.notice(), timestamp=int(time.time())-601),
                          self.server.sign(self.sender.notice(), timestamp=int(time.time())+601)):
            self.assertEqual(self.server.deliver(sent, hdr), (401, 'unauthenticated'))
            self.counts(0, 0)

    def test_invalid_signed_content_closed(self):
        for change in ({'kind': 'refunded'}, {'amount': True}, {'amount': 45.0},
                       {'extra': 'unrecognized'}, {'occurred': int(time.time())+1000}):
            with self.subTest(change=change):
                self.send(400, 'invalid_notice', **change)
                self.counts(0, 0)
        for body in (b'{', b'null', b'{"event":"x","event":"y"}'):
            self.assertEqual(self.server.deliver(*self.server.sign(body)), (400, 'invalid_notice'))
        self.counts(0, 0)

    def test_credit_insert_failure_rolls_back_event_and_allows_retry(self):
        from contextlib import closing
        with closing(sqlite3.connect(self.db.as_uri() + '?mode=rw', uri=True)) as db:
            db.execute("CREATE TRIGGER qa_block BEFORE INSERT ON credits BEGIN SELECT RAISE(ABORT,'test'); END")
            self.send(503, 'ledger_unavailable')
            self.counts(0, 0)
            db.execute('DROP TRIGGER qa_block')
        self.send(200, 'credited')
        self.counts(1, 1)

    def test_signed_duplicate_fields_and_oversize_payload_rejected(self):
        body, _ = self.server.sign(self.sender.notice())
        self.assertEqual(self.server.deliver(*self.server.sign(b'{"event":"different",'+body[1:])),
                         (400, 'invalid_notice'))
        self.assertEqual(self.server.deliver(*self.server.sign(b' ' * 4097)), (400, 'invalid_request'))
        self.counts(0, 0)

    def test_no_request_or_secret_in_server_output(self):
        msg = self.server.sign(self.sender.notice(event='synthetic-log-canary'))
        self.assertEqual(self.server.deliver(*msg), (200, 'credited'))
        self.assertEqual(self.server.deliver(*msg, route='/synthetic-log-canary'), (404, 'not_found'))
        stdout, stderr = self.server.close()
        self.assertEqual((stdout, stderr), (b'', b''))

