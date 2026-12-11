"""Synthetic cash orders only. Run with qa_pg/with_cluster.py, never against a service."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic

import psycopg

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from qa_pg.with_cluster import SCRATCH, tool

SOURCE = 'idcard_run'
TARGET = 'idcard_restore_rehearsal'
PG_ENV = {'PGUSER', 'PGPASSWORD', 'PGHOST', 'PGPORT', 'PGDATABASE'}


def need(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def private_launcher():
    e = os.environ
    need(set(k.upper() for k in e if k.upper().startswith('PG')) == PG_ENV
         and e.get('PGHOST') == '127.0.0.1' and e.get('PGDATABASE') == SOURCE
         and e.get('PGUSER') == 'idcard_app' and e.get('PGPASSWORD')
         and e.get('DJANGO_SETTINGS_MODULE') == 'config.postgres' and e.get('DJANGO_SECRET_KEY')
         and re.fullmatch('[a-f0-9]{64}', e.get('IDCARD_RUN_MARKER', ''))
         and e['PGPORT'].isdigit() and 1024 <= int(e['PGPORT']) <= 65535 and e['PGPORT'] != '5432',
         'Refusing: use the private with_cluster.py launcher, not demo or service settings')
    matches = []
    for pidfile in SCRATCH.glob('idcard-pg-run-*/data/postmaster.pid'):
        try:
            lines = pidfile.read_text(encoding='utf-8').splitlines()
            data = pidfile.resolve().parent
            if (len(lines) >= 8 and data.parent.parent == SCRATCH.resolve() and data.name == 'data'
                    and Path(lines[1]).resolve() == data and lines[3] == e['PGPORT']
                    and lines[5] == '127.0.0.1' and lines[7].strip() == 'ready'):
                matches.append((data.parent, int(lines[2])))
        except FileNotFoundError:  # Another independent rehearsal just exited.
            continue
    need(len(matches) == 1, 'Refusing: no unique live private scratch postmaster for this port')
    return matches[0]


def prove(cursor, name, started, expected_oid=None):
    cursor.execute("""SELECT current_database(), current_user, host(inet_server_addr()), inet_server_port(),
        extract(epoch from pg_postmaster_start_time()), d.oid, pg_get_userbyid(d.datdba),
        (SELECT shobj_description(oid,'pg_database') FROM pg_database WHERE datname='idcard_run')
        FROM pg_database d WHERE d.datname=current_database()""")
    db, user, host, port, epoch, oid, owner, nonce = cursor.fetchone()
    need((db, user, owner, host, str(port), nonce) == (name, 'idcard_app', 'idcard_app', '127.0.0.1',
         os.environ['PGPORT'], os.environ['IDCARD_RUN_MARKER']) and abs(float(epoch) - started) < 3
         and (expected_oid is None or expected_oid == oid), 'Refusing: database identity/cluster proof mismatch')
    return oid


def start_app(name, started, oid):
    os.environ['PGDATABASE'] = name
    import django
    django.setup()
    from django.db import connection
    need(connection.vendor == 'postgresql', 'Refusing non-PostgreSQL app')
    with connection.cursor() as cur:
        prove(cur, name, started, oid)


def client_for(user_id):
    from django.contrib.auth import get_user_model
    from django.test import Client
    client = Client(HTTP_HOST='localhost')
    client.force_login(get_user_model().objects.get(pk=user_id))
    return client


def post(client, path, redirect):
    response = client.post(path, {})
    need(response.status_code == 302 and response.get('Location') == redirect, 'Order/receipt POST not acknowledged')


def seed():
    from django.contrib.auth import get_user_model
    from django.db import transaction
    from orders.models import IDOrder, CashReceipt
    from portal.models import School, Membership
    from schooldesk.models import Section, Child, GuardianLink
    User = get_user_model()
    need(not any(m.objects.exists() for m in (User, School, IDOrder, CashReceipt, Child)), 'Refusing nonempty source')
    families = []
    for school_no in range(2):
        with transaction.atomic():
            school = School.objects.create(name=f'Synthetic restore {school_no}')
            section = Section.objects.create(school=school, name='QA')

            def member(role, suffix=''):
                user = User.objects.create_user(username=f'restore-{school_no}-{role}{suffix}')
                Membership.objects.create(user=user, school=school, role=role)
                return user

            vp, finance = member('vp'), member('finance')
            for roll in (1, 2):
                parent = member('parent', roll)
                child = Child.objects.create(parent=parent, section=section, roll=roll,
                                             school_name=f'Synthetic child {school_no}-{roll}')
                link = GuardianLink.objects.create(parent=parent, child=child, school=school, verified_by=vp)
                families.append(dict(school=school.pk, section=section.pk, parent=parent.pk, child=str(child.pk),
                                     name=child.school_name, guardian=link.pk, vp=vp.pk, finance=finance.pk))
    for f in families:
        post(client_for(f['parent']), f"/orders/parent/{f['child']}/open/", '/orders/parent/')
        order = IDOrder.objects.get(child_id=f['child'], school_id=f['school'], price_inr=45)
        post(client_for(f['vp']), f'/orders/vp/{order.pk}/issue/', '/orders/vp/')
        receipt = CashReceipt.objects.get(order=order, issued_by_id=f['vp'])
        f.update(order=order.pk, receipt=str(receipt.pk), opened=order.opened_at.isoformat(), issued=receipt.issued_at.isoformat())
    return families


def verify(families, replay=False):
    from orders.models import CashReceipt, IDOrder
    from portal.models import School, Membership
    from schooldesk.models import Child, GuardianLink, Section
    need([m.objects.count() for m in (School, Section, Membership, Child, GuardianLink, IDOrder, CashReceipt)]
         == [2, 2, 8, 4, 4, 4, 4], 'Wrong total cardinality')
    for f in families:
        need(GuardianLink.objects.filter(pk=f['guardian'], child_id=f['child'], parent_id=f['parent'],
             school_id=f['school'], verified_by_id=f['vp'], child__parent_id=f['parent'],
             child__section_id=f['section'], child__section__school_id=f['school'], child__school_name=f['name']).exists(),
             'Family/guardian/section tenant mismatch')
        for role in ('vp', 'parent', 'finance'):
            need(Membership.objects.filter(user_id=f[role], school_id=f['school'], role=role, active=True).exists(),
                 'User role or tenant mismatch')
        receipt = CashReceipt.objects.select_related('order').get(pk=f['receipt'], order_id=f['order'],
            issued_by_id=f['vp'], order__child_id=f['child'], order__school_id=f['school'], order__price_inr=45)
        need((receipt.issued_at.isoformat(), receipt.order.opened_at.isoformat()) == (f['issued'], f['opened']),
             'Receipt or order timestamps changed')
        parent, finance = client_for(f['parent']), client_for(f['finance'])
        for client, path, key in ((parent, '/orders/parent/', 'parent'), (finance, '/orders/finance/', 'school')):
            page = client.get(path)
            need(page.status_code == 200, 'Cannot read authenticated app view')
            html = page.content.decode()
            need(all((other['receipt'] in html) == (other[key] == f[key]) for other in families),
                 'Receipt missing or visible outside family/ledger')
        if replay:
            post(parent, f"/orders/parent/{f['child']}/open/", '/orders/parent/')
            post(client_for(f['vp']), f"/orders/vp/{f['order']}/issue/", '/orders/vp/')


def pgtool(name, *args):
    result = subprocess.run([tool(name), *args], capture_output=True, timeout=120)
    need(result.returncode == 0, f'{name} failed (exit {result.returncode})')
    return result.stdout


def main():
    scratch, started = private_launcher()
    if sys.argv[1:] == ['--verify-target']:
        payload = json.load(sys.stdin)
        start_app(TARGET, started, payload['oid'])
        verify(payload['families'], replay=True)
        verify(payload['families'])  # Re-read every identity after ALL original POSTs were repeated.
        return
    need(not sys.argv[1:], 'Refusing arbitrary database/command arguments')
    with psycopg.connect(autocommit=True, connect_timeout=5) as source, source.cursor() as cur:
        source_oid = prove(cur, SOURCE, started)
        start_app(SOURCE, started, source_oid)
        families = seed()
        verify(families)
        with TemporaryDirectory(dir=scratch, prefix='restore-') as work:
            archive = Path(work) / 'synthetic.dump'
            begin = monotonic()
            pgtool('pg_dump', '--no-password', '--format=custom', '--file', archive, '--dbname', SOURCE)
            dump_s = monotonic() - begin
            toc = pgtool('pg_restore', '--list', archive)
            need(all(b'TABLE DATA public ' + name in toc for name in
                     (b'orders_idorder ', b'orders_cashreceipt ', b'schooldesk_guardianlink ')), 'Unreadable/missing archive data')
            archive_sha = hashlib.sha256(archive.read_bytes()).hexdigest()
            begin = monotonic()
            prove(cur, SOURCE, started, source_oid)
            cur.execute('SELECT oid FROM pg_database WHERE datname=%s', (TARGET,))
            need(cur.fetchone() is None, 'Refusing existing restore target')
            cur.execute('CREATE DATABASE idcard_restore_rehearsal TEMPLATE template0')  # Never drop/reuse.
            cur.execute('SELECT oid FROM pg_database WHERE datname=%s', (TARGET,))
            oid = cur.fetchone()[0]
            need(oid != source_oid, 'Refusing source as target')
            with psycopg.connect(dbname=TARGET, connect_timeout=5) as target, target.cursor() as t:
                prove(t, TARGET, started, oid)
                t.execute("SELECT count(*) FROM pg_class WHERE relnamespace='public'::regnamespace")
                need(t.fetchone() == (0,), 'Refusing nonempty restore target')
            restore_begin = monotonic()
            pgtool('pg_restore', '--no-password', '--exit-on-error', '--single-transaction', '--no-owner',
                   '--no-acl', '--dbname', TARGET, archive)
            restore_s = monotonic() - restore_begin
            result = subprocess.run([sys.executable, '-B', __file__, '--verify-target'],
                input=json.dumps(dict(oid=oid, families=families)), text=True, timeout=120)
            need(result.returncode == 0, 'Restored app verification failed')
            recovery_s = monotonic() - begin
            print('RESTORE_RESULT', json.dumps(dict(passed=True, source=SOURCE, target=TARGET, source_oid=source_oid,
                target_oid=oid, families=len(families), schools=len({f['school'] for f in families}),
                orders=len({f['order'] for f in families}), receipts=len({f['receipt'] for f in families}),
                archive_bytes=archive.stat().st_size, archive_sha256=archive_sha, dump_seconds=round(dump_s, 3),
                restore_seconds=round(restore_s, 3), recovery_through_app_replay_seconds=round(recovery_s, 3))))


if __name__ == '__main__':
    main()
