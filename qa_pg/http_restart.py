"""Use with qa_pg/with_cluster.py only. --families 1 exercises just the restart sentinel."""
import argparse
from collections import Counter
from contextlib import contextmanager
from html.parser import HTMLParser
from http.cookies import SimpleCookie
from http.client import HTTPConnection
import json
import math
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


class Inputs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.values = {}

    def handle_starttag(self, tag, pairs):
        a = dict(pairs)
        if tag == 'input' and a.get('type') == 'hidden':
            self.values[a.get('name')] = a.get('value')


class Browser:
    def __init__(self, port):
        self.port = port
        self.cookies = {}

    def request(self, path, data=None):
        conn = HTTPConnection('127.0.0.1', self.port, timeout=15)
        try:
            headers = {'Cookie': '; '.join(f'{k}={v}' for k, v in self.cookies.items())}
            if data is not None:
                headers['Content-Type'] = 'application/x-www-form-urlencoded'
            conn.request('GET' if data is None else 'POST', path, None if data is None else urlencode(data), headers)
            r = conn.getresponse()
            for k, v in r.getheaders():
                if k.lower() == 'set-cookie':
                    self.cookies.update({a: b.value for a, b in SimpleCookie(v).items()})
            return r.status, r.getheader('Location'), r.read().decode('utf-8')
        finally:
            conn.close()

    def fields(self, path):
        status, _, body = self.request(path)
        require(status == 200, 'could not read HTML form')
        fields = Inputs()
        fields.feed(body)
        return fields.values


@contextmanager
def app(port):
    # Test only; this is not a production WSGI configuration.
    cmd = [sys.executable, '-B', 'manage.py', 'runserver', f'127.0.0.1:{port}', '--noreload']
    proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(160):
            require(proc.poll() is None, 'test app exited before ready')
            try:
                if Browser(port).request('/login/')[0] == 200:
                    break
            except OSError:
                pass
            time.sleep(.1)
        else:
            raise RuntimeError('test app readiness timeout')
        yield proc.pid
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(5)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--families', type=int, default=1000)
    parser.add_argument('--workers', type=int, default=8)
    args = parser.parse_args()
    require(1 <= args.families <= 1000 and 1 <= args.workers <= 16, 'invalid rehearsal size')
    marker = os.getenv('IDCARD_RUN_MARKER', '')
    require(len(marker) == 64 and os.getenv('PGHOST') == '127.0.0.1' and os.getenv('PGDATABASE') == 'idcard_run' and os.getenv('DJANGO_SETTINGS_MODULE') == 'config.postgres', 'requires new disposable cluster launcher')
    import django
    django.setup()
    from django.contrib.auth import get_user_model
    from django.contrib.auth.hashers import make_password
    from django.db import connection, transaction
    from django.urls import reverse
    from orders.models import CashReceipt, IDOrder
    from portal.models import Membership, School
    from schooldesk.models import Child, FormRevision, GuardianLink, Section
    require(connection.vendor == 'postgresql', 'wrong database engine')
    with connection.cursor() as cur:
        cur.execute("SELECT shobj_description(oid,'pg_database') FROM pg_database WHERE datname=current_database()")
        require(cur.fetchone() == (marker,), 'wrong database nonce')
    require(not School.objects.exists(), 'fixture database must be empty')
    if args.families > 1:
        from qa.http_cohort import run_wave
    User = get_user_model()
    pw = secrets.token_urlsafe(32)
    digest = make_password(pw)
    with transaction.atomic():
        school = School.objects.create(name='HTTP synthetic')
        vp = User.objects.create(username='http-vp', password='!')
        Membership.objects.create(school=school, user=vp, role='vp')
        section = Section.objects.create(school=school, name='HTTP QA')
        users = User.objects.bulk_create([User(username=f'http-{i}', password=digest) for i in range(args.families)])
        Membership.objects.bulk_create([Membership(user=u, school=school, role='parent') for u in users])
        children = Child.objects.bulk_create([Child(parent=u, section=section, roll=i, school_name=f'QA {i}') for i,u in enumerate(users,1)])
        GuardianLink.objects.bulk_create([GuardianLink(parent=u, child=c, school=school, verified_by=vp) for u,c in zip(users,children)])
    fixtures = [(u.username, pw, c.pk, f'Card {i}') for i,(u,c) in enumerate(zip(users,children),1)]
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
    browser = Browser(port)
    base = f'http://127.0.0.1:{port}'
    path = reverse('schooldesk:child',args=[children[0].pk])
    order = reverse('orders:open',args=[children[0].pk])
    desk = reverse('orders:parent')
    mid = 1 + (args.families-1)//2
    rows = []
    start = time.monotonic()
    with app(port) as first:
        login = browser.fields('/login/')
        require(browser.request('/login/', {**login, 'username':users[0].username,'password':pw})[0] == 302, 'HTTP login failed')
        fields = browser.fields(path)
        payload = {**fields, 'printed_name':fixtures[0][3], 'id_consent':'on'}
        require(browser.request(path,payload)[:2] == (302,path), 'initial save not acknowledged')
        order_payload = {'csrfmiddlewaretoken':fields['csrfmiddlewaretoken']}
        require(browser.request(order,order_payload)[:2] == (302,desk), 'initial order not acknowledged')
        if mid > 1:
            rows.extend(run_wave(base, fixtures[1:mid], args.workers))
    with app(port) as second:
        require(first != second, 'did not start a distinct app process')
        # Keep original client cookie and original request bodies after process death.
        replay = browser.request(path,payload)[0]
        require(replay == 409, 'stale form was not rejected after restart')
        require(browser.request(order,order_payload)[:2] == (302,desk), 'order replay failed')
        if args.families > mid:
            rows.extend(run_wave(base, fixtures[mid:], args.workers))
    wall = time.monotonic()-start
    expected_forms = Counter((c.pk,u.pk,f[3],True) for c,u,f in zip(children,users,fixtures))
    actual_forms = Counter(FormRevision.objects.values_list('child_id','actor_id','printed_name','id_consent'))
    expected_orders = Counter((c.pk,school.pk,45) for c in children)
    actual_orders = Counter(IDOrder.objects.values_list('child_id','school_id','price_inr'))
    times = sorted(x['form_ms'] for x in rows if x['ok'] and x['form_ms'] is not None)
    errors = Counter(x['error'] for x in rows if not x['ok'])
    users_ok = Counter(x['user'] for x in rows if x['ok']) == Counter(u.username for u in users[1:]) and len(rows)==len(users)-1
    report = {'families':args.families,'worker_limit':args.workers,'http_journeys_completed':1+sum(x['ok'] for x in rows),'restart_sentinel_stale_post':replay,'fresh_process':first!=second,'seconds_including_restart':round(wall,2),'form_post_p95_ms_excluding_sentinel':round(times[math.ceil(.95*len(times))-1],2) if times else None,'errors':dict(errors),'forms':actual_forms.total(),'exact_form_owner_and_content':actual_forms==expected_forms,'orders':actual_orders.total(),'exact_orders_and_amounts':actual_orders==expected_orders,'cash_receipts':CashReceipt.objects.count(),'provider_payments_tested':False}
    ok = users_ok and actual_forms==expected_forms and actual_orders==expected_orders and report['cash_receipts']==0
    print('HTTP_RESTART_RESULT',json.dumps(dict(report,passed=ok)),flush=True)
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
