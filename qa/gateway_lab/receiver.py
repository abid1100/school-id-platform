"""QA only. Never imported or mounted by the application."""
import hashlib
import hmac
import json
import re
import sqlite3
import sys
import time
from contextlib import closing
from socketserver import TCPServer
from http.server import BaseHTTPRequestHandler

from .ledger import open_lab, record


class LoopbackServer(TCPServer):
    # TCPServer avoids HTTPServer's reverse DNS lookup at bind time.
    def handle_error(self, request, client_address):
        print('Test-only request aborted.', file=sys.stderr, flush=True)


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('Duplicate key')
    return obj


def valid(e):
    ids = ('event', 'payment', 'order', 'school')
    return (type(e) is dict and set(e) == {*ids, 'kind', 'amount', 'currency', 'occurred'}
            and all(type(e[k]) is str and re.fullmatch(r'[a-zA-Z0-9_-]{1,64}', e[k]) for k in ids)
            and e['kind'] in ('authorized', 'captured') and type(e['amount']) is int
            and 0 < e['amount'] <= 2**31-1 and type(e['currency']) is str
            and re.fullmatch(r'[A-Z]{3}', e['currency']) and type(e['occurred']) is int
            and 0 < e['occurred'] <= int(time.time()))


class Handler(BaseHTTPRequestHandler):
    timeout = 3

    def log_message(self, *args):
        pass  # No URLs, request data, headers or tracebacks in access logs.

    def reply(self, code, result):
        body = json.dumps({'result': result}).encode()
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_error(self, code, *args):
        self.reply(code, 'request_rejected')

    def one(self, name):
        entries = self.headers.get_all(name, [])
        return entries[0] if len(entries) == 1 else ''

    def do_POST(self):
        if self.path != '/qa-only/synthetic-payment-notice':
            return self.reply(404, 'not_found')
        length = self.one('Content-Length')
        if (self.one('Content-Type') != 'application/json' or 'Transfer-Encoding' in self.headers
                or not re.fullmatch(r'[0-9]{1,4}', length) or not 0 < int(length) <= 4096):
            return self.reply(400, 'invalid_request')
        stamp, signature = self.one('X-Lab-Time'), self.one('X-Lab-Signature')
        if (not re.fullmatch(r'[0-9]{10}', stamp) or abs(int(time.time())-int(stamp)) > 300
                or not re.fullmatch(r'[0-9a-f]{64}', signature)):
            return self.reply(401, 'unauthenticated')
        body = self.rfile.read(int(length))
        expected = hmac.digest(self.server.key, stamp.encode() + b'.' + body, 'sha256').hex()
        if len(body) != int(length) or not hmac.compare_digest(signature, expected):
            return self.reply(401, 'unauthenticated')
        try:
            event = json.loads(body.decode('utf-8'), object_pairs_hook=unique)
            if not valid(event):
                raise ValueError('Invalid notice')
        except (ValueError, RecursionError):
            return self.reply(400, 'invalid_notice')
        try:
            result = record(self.server.db, event, hashlib.sha256(body).hexdigest())
        except sqlite3.Error:
            result = 503, 'ledger_unavailable'
        self.reply(*result)


def main():
    if sys.argv[1:] != ['--enable-test-only']:
        raise SystemExit('Test-only receiver disabled.')
    try:
        cfg = json.loads(sys.stdin.buffer.readline(1024), object_pairs_hook=unique)
        if (type(cfg) is not dict or set(cfg) != {'key', 'run'} or not isinstance(cfg['key'], str)
                or not re.fullmatch(r'[0-9a-f]{64}', cfg['key'])):
            raise ValueError('Invalid config')
        key = bytes.fromhex(cfg['key'])
        directory, db = open_lab(cfg['run'])
    except (OSError, ValueError, sqlite3.Error):
        raise SystemExit('Invalid test-only startup configuration.') from None
    with closing(db), LoopbackServer(('127.0.0.1', 0), Handler) as server:
        server.key, server.db = key, db
        print(json.dumps({'run': directory.name, 'port': server.server_address[1]}), flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
