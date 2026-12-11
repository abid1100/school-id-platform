"""Simulated sender/receiver lifecycle for the lab only."""
import hashlib
import hmac
import http.client
import json
import queue
import subprocess
import sys
import threading
import time
from contextlib import closing

from .ledger import ROOT

ROUTE = '/qa-only/synthetic-payment-notice'


def notice(**changes):
    return dict(dict(event='notice-1', kind='captured', payment='pay-a', order='order-a',
                     school='school-a', amount=4500, currency='INR', occurred=1), **changes)


class Server:
    """Controls a separate receiver process; never takes a remote hostname."""
    def __init__(self, key, run=None):
        self.key = key
        self.proc = subprocess.Popen([sys.executable, '-B', '-m', 'qa.gateway_lab.receiver',
                                      '--enable-test-only'], cwd=ROOT, stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            self.proc.stdin.write(json.dumps({'key': key.hex(), 'run': run}).encode() + b'\n')
            self.proc.stdin.flush()
            ready = queue.Queue()
            threading.Thread(target=lambda: ready.put(self.proc.stdout.readline()), daemon=True).start()
            info = json.loads(ready.get(timeout=10))
            self.run, self.port = info['run'], info['port']
        except BaseException:
            self.close()
            raise RuntimeError('Test receiver did not become ready') from None

    def sign(self, obj, timestamp=None):
        body = obj if isinstance(obj, bytes) else json.dumps(obj, sort_keys=True, separators=(',', ':')).encode()
        stamp = str(int(time.time()) if timestamp is None else timestamp)
        signature = hmac.new(self.key, stamp.encode() + b'.' + body, hashlib.sha256).hexdigest()
        return body, {'X-Lab-Time': stamp, 'X-Lab-Signature': signature}

    def deliver(self, body, headers, route=ROUTE):
        with closing(http.client.HTTPConnection('127.0.0.1', self.port, timeout=5)) as conn:
            conn.request('POST', route, body, {'Content-Type': 'application/json', **headers})
            reply = conn.getresponse()
            return reply.status, json.loads(reply.read())['result']

    def post(self, obj):
        return self.deliver(*self.sign(obj))

    def close(self):
        if self.proc is None:
            return b'', b''
        proc, self.proc = self.proc, None
        proc.terminate()
        try:
            return proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            return proc.communicate()
