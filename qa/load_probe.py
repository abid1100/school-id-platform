"""Local load probe: many simultaneous family form submissions.

Runs against an isolated temporary PostgreSQL cluster (never the installed
service) or SQLite. Reports acknowledgement latency and correctness, not a
capacity guarantee.

Usage (from the project root):
    .venv/Scripts/python.exe -B qa/load_probe.py --users 1000 --workers 40
"""
import argparse
import json
import os
import secrets
import statistics
import sys
import tempfile
import threading
import time
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
os.chdir(PROJECT)
sys.path.insert(0, str(PROJECT))
SCRATCH = Path.home()/'AppData/Local/hermes/cache/scratch'
SCRATCH.mkdir(parents=True, exist_ok=True)
os.environ.update(DJANGO_SETTINGS_MODULE='config.settings', TMPDIR=str(SCRATCH), TEMP=str(SCRATCH),
                  TMP=str(SCRATCH), PYTHONDONTWRITEBYTECODE='1', DJANGO_SECRET_KEY=secrets.token_hex(32))

import django
django.setup()
from config import settings

parser = argparse.ArgumentParser()
parser.add_argument('--users', type=int, default=1000)
parser.add_argument('--workers', type=int, default=40)
parser.add_argument('--engine', choices=('sqlite', 'postgres'), default='sqlite')
args = parser.parse_args()

if args.engine == 'sqlite':
    settings.DATABASES['default'].update(NAME=':memory:', TEST={'NAME': ':memory:', 'MIRROR': None, 'MIGRATE': True})
    import django.test.utils
    django.test.utils.setup_test_environment()
    from django.db import connections
    connection = connections['default']
    old_config = (None, connection.settings_dict.copy())
    connection.creation.create_test_db(verbosity=0, autoclobber=True, serialize=False)
else:
    raise SystemExit('PostgreSQL mode requires the qa_pg cluster harness; run qa_pg/verify.py first.')

from django.core.management import call_command
from django.db import connections
call_command('migrate', verbosity=0, interactive=False)

from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from portal.models import Membership, School
from schooldesk.models import Child, GuardianLink, Section
from schooldesk.forms import ParentForm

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

client = Client()
client.force_login(parent)
url = reverse('schooldesk:parent_form', args=[child.pk]) if 'schooldesk:parent_form' in [
    f'{v.name}' for v in __import__('django.urls', fromlist=['get_resolver']).get_resolver().reverse_dict.keys()] else None
if url is None:
    from schooldesk import urls as schooldesk_urls
    names = [name for name in getattr(schooldesk_urls, 'urlpatterns', [])]
    url = reverse('schooldesk:parent')
print(f'Target view: {url}', flush=True)

results = []
results_lock = threading.Lock()
barrier = threading.Barrier(args.workers)


def worker(indexes):
    barrier.wait()
    local = []
    for index in indexes:
        client = Client()
        client.force_login(User.objects.get(username=f'load-parent-{index}'))
        page = client.get(url)
        field = page.context['form'].initial if hasattr(page.context.get('form'), 'initial') else {}
        payload = {key: value for key, value in (field or {}).items() if key in ('printed_name', 'notice_version')}
        payload['printed_name'] = f'Synthetic pupil {index}'
        payload['id_consent'] = 'on'
        started = time.perf_counter()
        response = client.post(url, payload)
        elapsed = (time.perf_counter() - started) * 1000
        local.append({'status': response.status_code, 'ms': round(elapsed, 1)})
    with results_lock:
        results.extend(local)


chunks = [list(range(start, min(start + 25, args.users))) for start in range(1, args.users + 1, 25)]
threads = [threading.Thread(target=worker, args=(chunk,)) for chunk in chunks[:args.workers]]
for thread in threads:
    thread.start()
started = time.perf_counter()
for thread in threads:
    thread.join()
wall = time.perf_counter() - started

latencies = sorted(row['ms'] for row in results)
statuses = {}
for row in results:
    statuses[row['status']] = statuses.get(row['status'], 0) + 1


def percentile(values, fraction):
    if not values:
        return None
    index = min(len(values) - 1, int(round(fraction * (len(values) - 1))))
    return values[index]


from schooldesk.models import FormRevision
summary = {
    'engine': args.engine,
    'requested_users': args.users,
    'submitted': len(results),
    'wall_seconds': round(wall, 2),
    'requests_per_second': round(len(results) / wall, 1) if wall else None,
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
ok = statuses.get(200, 0) == len(results) and summary['form_revisions_saved'] == args.users
print('RESULT:', 'PASS' if ok else 'FAIL')
if args.engine == 'sqlite':
    connection.creation.destroy_test_db(old_config[1]['NAME'], verbosity=0)
    django.test.utils.teardown_test_environment()
sys.exit(0 if ok else 1)
