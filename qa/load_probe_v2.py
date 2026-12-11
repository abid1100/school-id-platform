"""Local load probe: many simultaneous family form submissions.

Runs against an isolated temporary SQLite database (never the user's demo DB)
or a temporary PostgreSQL cluster. Reports acknowledgement latency and
correctness, not a capacity guarantee.

Usage (from the project root):
    .venv/Scripts/python.exe -B qa/load_probe_v2.py --users 1000 --workers 40
"""
import argparse
import json
import os
import secrets
import sys
import threading
import time
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
os.chdir(PROJECT)
sys.path.insert(0, str(PROJECT))
SCRATCH = Path.home()/'AppData/Local/hermes/cache/scratch'
SCRATCH.mkdir(parents=True, exist_ok=True)
# A caller supplying config.postgres (see qa_pg/load_probe.py) keeps it; the
# standalone default stays on an isolated in-memory SQLite database.
if '--engine' not in sys.argv or sys.argv[sys.argv.index('--engine') + 1] != 'postgres':
    os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings'
os.environ.update(TMPDIR=str(SCRATCH), TEMP=str(SCRATCH), TMP=str(SCRATCH),
                  PYTHONDONTWRITEBYTECODE='1', DJANGO_SECRET_KEY=secrets.token_hex(32))

import django
django.setup()
from django.conf import settings
# The Django test client uses the "testserver" host, which Django normally
# allows only inside the test runner. These probes run standalone.
if 'testserver' not in settings.ALLOWED_HOSTS:
    settings.ALLOWED_HOSTS.append('testserver')

parser = argparse.ArgumentParser()
parser.add_argument('--users', type=int, default=1000)
parser.add_argument('--workers', type=int, default=40)
parser.add_argument('--engine', choices=('sqlite', 'postgres'), default='sqlite')
args = parser.parse_args()
if not (1 <= args.users <= 10000 and 1 <= args.workers <= 100):
    parser.error('use 1..10000 families and 1..100 workers')

if args.engine == 'sqlite':
    settings.DATABASES['default'].update(NAME=':memory:', TEST={'NAME': ':memory:', 'MIRROR': None, 'MIGRATE': True})
    import django.test.utils
    django.test.utils.setup_test_environment()
    from django.db import connections
    connection = connections['default']
    old_config = (None, connection.settings_dict.copy())
    connection.creation.create_test_db(verbosity=0, autoclobber=True, serialize=False)
else:
    if os.environ.get('DJANGO_SETTINGS_MODULE') != 'config.postgres':
        raise SystemExit('--engine postgres requires DJANGO_SETTINGS_MODULE=config.postgres. '
                         'Use qa_pg/load_probe.py, which supplies a private cluster.')
    for key in ('PGHOST', 'PGPORT', 'PGDATABASE', 'PGUSER', 'PGPASSWORD'):
        if not os.environ.get(key):
            raise SystemExit(f'{key} must be set for --engine postgres')
    from django.db import connections
    connection = connections['default']
    marker = os.environ.get('IDCARD_DISPOSABLE_MARKER', '')
    if connection.vendor != 'postgresql' or len(marker) != 64 or os.environ['PGHOST'] != '127.0.0.1' or os.environ['PGDATABASE'] != 'idcard_load':
        raise SystemExit('Refusing unverified database. Use qa_pg/load_probe.py.')
    with connection.cursor() as cur:
        cur.execute("SELECT shobj_description(oid,'pg_database') FROM pg_database WHERE datname=current_database()")
        if cur.fetchone() != (marker,):
            raise SystemExit('Refusing database without this run marker')

from django.core.management import call_command
call_command('migrate', verbosity=0, interactive=False)

from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from portal.models import Membership, School
from schooldesk.models import Child, FormRevision, GuardianLink, Section

school = School.objects.create(name='Load Synthetic School')
User = get_user_model()
teacher = User.objects.create_user(username='load-teacher')
Membership.objects.create(user=teacher, school=school, role='teacher')
section = Section.objects.create(school=school, teacher=teacher, name='Load 9A')
print(f'Seeding {args.users} synthetic families...', flush=True)
for index in range(1, args.users + 1):
    parent = User.objects.create_user(username=f'load-parent-{index}')
    Membership.objects.create(user=parent, school=school, role='parent')
    child = Child.objects.create(section=section, roll=index, school_name=f'Synthetic pupil {index}', parent=parent)
    GuardianLink.objects.create(child=child, school=school, parent=parent, verified_by=teacher)

accounts = {index: User.objects.get(username=f'load-parent-{index}') for index in range(1, args.users + 1)}
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from html.parser import HTMLParser
from orders.models import IDOrder

class Fields(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'input' and attrs.get('type') == 'hidden':
            self.hidden[attrs.get('name')] = attrs.get('value')


def worker(index):
    stage = 'session'
    ms = None
    try:
        client = Client(enforce_csrf_checks=True, HTTP_HOST='localhost')
        client.force_login(accounts[index])
        child = Child.objects.get(section=section, roll=index)
        url = reverse('schooldesk:child', args=[child.pk])
        stage = 'open form'
        page = client.get(url)
        if page.status_code != 200:
            raise ValueError(f'HTTP {page.status_code}')
        fields = Fields()
        fields.feed(page.content.decode())
        payload = {k: fields.hidden[k] for k in ('version', 'csrfmiddlewaretoken')}
        stage = 'submit form'
        started = time.perf_counter()
        response = client.post(url, dict(payload, printed_name=f'Card name {index}', id_consent='on'))
        if (response.status_code, response.get('Location')) != (302, url):
            raise ValueError(f'HTTP {response.status_code} or wrong redirect')
        ms = round((time.perf_counter() - started) * 1000, 1)
        for stage in ('open order', 'retry order'):
            response = client.post(reverse('orders:open', args=[child.pk]), {'csrfmiddlewaretoken': payload['csrfmiddlewaretoken']})
            if (response.status_code, response.get('Location')) != (302, reverse('orders:parent')):
                raise ValueError(f'HTTP {response.status_code} or wrong redirect')
        return {'status': 'ok', 'ms': ms}
    except Exception as exc:
        return {'status': f'{stage}: {type(exc).__name__}: {str(exc)[:100]}', 'ms': ms}
    finally:
        connections.close_all()


started = time.perf_counter()
with ThreadPoolExecutor(max_workers=min(args.users, args.workers)) as pool:
    results = list(pool.map(worker, range(1, args.users + 1)))
wall = time.perf_counter() - started

latencies = sorted(row['ms'] for row in results if row['ms'] is not None)
statuses = {}
for row in results:
    statuses[row['status']] = statuses.get(row['status'], 0) + 1


def percentile(values, fraction):
    if not values:
        return None
    index = min(len(values) - 1, int(round(fraction * (len(values) - 1))))
    return values[index]


actual_forms = Counter(FormRevision.objects.values_list('child__roll', 'actor_id', 'printed_name', 'id_consent'))
expected_forms = Counter((i, user.pk, f'Card name {i}', True) for i, user in accounts.items())
actual_orders = Counter(IDOrder.objects.values_list('child__roll', 'school_id', 'price_inr'))
expected_orders = Counter((i, school.pk, 45) for i in accounts)
summary = {
    'worker_limit': args.workers,
    'forms_missing_or_wrong': (expected_forms - actual_forms).total(), 'unexpected_forms': (actual_forms - expected_forms).total(),
    'orders_saved': actual_orders.total(), 'orders_missing_or_wrong': (expected_orders - actual_orders).total(), 'unexpected_orders': (actual_orders - expected_orders).total(),
    'engine': args.engine,
    'requested_users': args.users,
    'acknowledged_forms': len(latencies),
    'wall_seconds': round(wall, 2),
    'completed_families_per_second': round(statuses.get('ok', 0) / wall, 1) if wall else None,
    'status_counts': statuses,
    'latency_ms': {
        'p50': percentile(latencies, 0.50),
        'p95': percentile(latencies, 0.95),
        'p99': percentile(latencies, 0.99),
        'max': round(max(latencies), 1) if latencies else None,
    },
    'form_revisions_saved': FormRevision.objects.count(),
    'expected_form_revisions': args.users,
}
print(json.dumps(summary, indent=2))
ok = statuses.get('ok') == args.users and actual_forms == expected_forms and actual_orders == expected_orders
print('RESULT:', 'PASS' if ok else 'FAIL')
if args.engine == 'sqlite':
    connection.creation.destroy_test_db(old_config[1]['NAME'], verbosity=0)
    django.test.utils.teardown_test_environment()
sys.exit(0 if ok else 1)
