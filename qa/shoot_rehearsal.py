"""End-to-end synthetic shoot rehearsal on an isolated in-memory database.

Command (from the project root):
    .venv/Scripts/python.exe -B qa/shoot_rehearsal.py

Covers: operations scope -> teacher roster confirmation -> photographer tablet
taps -> local EXIF importer -> studio manifest upload -> candidate report, plus
role and school isolation. No real pupils, no images opened, no print release.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
os.chdir(PROJECT)
sys.path.insert(0, str(PROJECT))
os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings'
SCRATCH = Path.home()/'AppData/Local/hermes/cache/scratch'
SCRATCH.mkdir(parents=True, exist_ok=True)
os.environ.update(TMPDIR=str(SCRATCH), TEMP=str(SCRATCH), TMP=str(SCRATCH), PYTHONDONTWRITEBYTECODE='1')

import django
django.setup()
from config import settings
settings.DATABASES['default'].update(NAME=':memory:', TEST={'NAME': ':memory:', 'MIRROR': None, 'MIGRATE': True})

import django.test.utils
django.test.utils.setup_test_environment()
from django.test.runner import DiscoverRunner
from django.db import connections

runner = DiscoverRunner(verbosity=0)
connection = connections['default']
old_config = (None, connection.settings_dict.copy())
connection.creation.create_test_db(verbosity=0, autoclobber=True, serialize=False)

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.urls import reverse

from operations.models import Assignment
from portal.models import Membership, School
from schooldesk.models import Child, Section

steps = []


def step(label, ok, detail=''):
    steps.append((label, bool(ok), detail))
    print(('PASS ' if ok else 'FAIL ') + label + ((' :: ' + str(detail)) if detail else ''))


def exif_parts(epoch_ms):
    """EXIF local date/fraction for a UTC epoch millisecond value (+05:30 camera)."""
    utc = datetime(1970, 1, 1) + timedelta(milliseconds=int(epoch_ms))
    local = utc + timedelta(minutes=330)
    return local.strftime('%Y:%m:%d %H:%M:%S'), f'{int(epoch_ms) % 1000:03d}'


# --- synthetic school ----------------------------------------------------
school = School.objects.create(name='Rehearsal Synthetic School')
other_school = School.objects.create(name='Other Synthetic School')
User = get_user_model()
users = {}
for key, role in [('ops', 'ops'), ('vp', 'vp'), ('teacher', 'teacher'),
                  ('capture', 'photographer'), ('studio', 'studio'), ('parent', 'parent')]:
    user = User.objects.create_user(username=f'rehearsal-{key}')
    Membership.objects.create(user=user, school=school, role=role)
    users[key] = user
outsider = User.objects.create_user(username='rehearsal-outsider')
Membership.objects.create(user=outsider, school=other_school, role='teacher')

section = Section.objects.create(school=school, teacher=users['teacher'], name='Rehearsal 9A')
for roll in (1, 2, 4, 7):
    Child.objects.create(section=section, roll=roll, school_name=f'Synthetic pupil {roll}')
capture = Assignment.objects.create(school=school, assignee=users['capture'], lane='photographer', code='capture')
studio = Assignment.objects.create(school=school, assignee=users['studio'], lane='studio', code='studio')
from shoot.models import ShootScope
ShootScope.objects.create(section=section, capture_assignment=capture, studio_assignment=studio, configured_by=users['ops'])

clients = {}
for key, user in users.items():
    client = Client()
    client.force_login(user)
    clients[key] = client

# --- 1. operations scope -------------------------------------------------
ops_target = reverse('shoot:scope_list')
r = clients['ops'].post(ops_target, {'section': section.pk, 'capture_assignment': capture.pk,
                                     'studio_assignment': studio.pk})
step('ops scope pairing created', r.status_code == 302, f'HTTP {r.status_code}')
scope = ShootScope.objects.get()
step('ops scope is bound to one section', scope.section_id == section.pk)

# --- 2. teacher confirms the roster --------------------------------------
prep = reverse('shoot:prepare', args=[scope.pk])
page = clients['teacher'].get(prep)
step('teacher prep lists class rolls', '1, 2, 4, 7' in page.content.decode(), f'HTTP {page.status_code}')
r = clients['teacher'].post(prep, {'roster_source': 'class', 'confirmed_count': 4, 'confirmed': 'on'})
step('teacher confirmed the roster', r.status_code == 302, f'HTTP {r.status_code}')
from shoot.models import ShootSession
session = ShootSession.objects.get()
step('session snapshotted the roster', session.roster == [1, 2, 4, 7], session.roster)

# --- 3. photographer tablet taps -----------------------------------------
tap_url = reverse('shoot:tap', args=[session.pk])


def tap(action, roll=None):
    """Return (response, submitted-data). The submitted data can be replayed verbatim."""
    page = clients['capture'].get(reverse('shoot:capture_session', args=[session.pk]))
    if roll is None:
        token = page.context['head']['token']
    else:
        token = next(btn['token'] for row in page.context['rows'] if row['roll'] == roll
                     for btn in row['actions'] if btn['value'] == action)
    data = {'revision': page.context['session'].revision, 'action': action, 'token': token}
    if roll is not None:
        data['roll'] = roll
    return clients['capture'].post(tap_url, data), data


r, _ = tap('start')
step('tablet session started', r.status_code == 302, f'HTTP {r.status_code}')
last = None
for roll in (1, 2, 4):
    tap('in_process', roll)
    time.sleep(0.06)
    last, last_data = tap('done', roll)
    time.sleep(0.06)
r, _ = tap('absent', 7)
step('roll 7 marked absent', r.status_code == 302, f'HTTP {r.status_code}')
r, _ = tap('end')
step('tablet session ended', r.status_code == 302, f'HTTP {r.status_code}')

# a replayed tap must not append a second event
before = session.events.count()
replay = clients['capture'].post(tap_url, last_data)
step('replayed tap did not append an event', session.events.count() == before and replay.status_code in (302, 409),
     f'{session.events.count()} events, HTTP {replay.status_code}')

from shoot.capture import read_log
states, windows, uncertain = read_log(session.events.all())
step('three usable windows, roll 7 has none', sorted(windows) == [1, 2, 4] and not uncertain, sorted(windows))
roll4 = windows[4]

# --- 4. local EXIF importer on synthetic JPEGs --------------------------
scratch = Path(tempfile.mkdtemp(prefix='rehearsal-photos-', dir=str(SCRATCH)))
folder = scratch/'photos'
folder.mkdir()
from studio_import.example import tile

inside = roll4['start_ms'] + 1
date, fraction = exif_parts(inside)
(folder/'a-in1.jpg').write_bytes(tile(date=date, fraction=fraction, offset='+05:30'))
(folder/'a-in2.jpg').write_bytes(tile(date=date, fraction=fraction, offset='+05:30', blue=True))
boundary_date, boundary_fraction = exif_parts(roll4['end_ms'])
(folder/'b-boundary.jpg').write_bytes(tile(date=boundary_date, fraction=boundary_fraction, offset='+05:30', blue=True))
(folder/'c-nozone.jpg').write_bytes(tile(date=date, fraction=fraction, offset=None, blue=True))

proc = subprocess.run([sys.executable, '-B', '-m', 'studio_import', '--correction-ms', '0', str(folder)],
                      capture_output=True, text=True, cwd=str(PROJECT), timeout=30)
step('studio_import CLI exit 0', proc.returncode == 0, proc.stderr.strip()[:200])
manifest_text = proc.stdout.strip()
manifest = json.loads(manifest_text)
by_id = {row['id']: row['time_ms'] for row in manifest}
step('CLI read the EXIF second exactly', by_id.get('synthetic-001') == inside, by_id)
step('CLI held the frame with no timezone', by_id.get('synthetic-004') is None, by_id)
step('CLI kept the boundary frame with its exact time', by_id.get('synthetic-003') == roll4['end_ms'], by_id)

# --- 5. studio upload and candidate report ------------------------------
studio_target = reverse('shoot:studio_session', args=[session.pk])
page = clients['studio'].get(studio_target)
body = page.content.decode()
step('studio desk shows the tablet timing reference', 'Tablet timing reference' in body, f'HTTP {page.status_code}')
step('studio desk lists the roll 4 window', f"Roll 4: {roll4['start_ms']}" in body)

csrf = Client(enforce_csrf_checks=True)
csrf.force_login(users['studio'])
csrf.get(studio_target)
r = csrf.post(studio_target, {'format': 'json', 'manifest': SimpleUploadedFile('synthetic.json', manifest_text.encode())},
              HTTP_X_CSRFTOKEN=csrf.cookies['csrftoken'].value, follow=True)
report = r.content.decode()
step('studio upload produced a candidate report', r.status_code == 200 and 'Candidate report' in report, f'HTTP {r.status_code}')

from shoot.models import Manifest
record = Manifest.objects.get(session=session)
rows = {row['roll']: row['frames'] for row in record.result['rows']}
step('both inside frames stayed with roll 4', rows.get(4) == ['synthetic-001', 'synthetic-002'], rows)
step('rolls 1 and 2 kept no candidates', rows.get(1) == [] and rows.get(2) == [], rows)
step('absent roll 7 kept no candidates', rows.get(7) == [], rows)
holds = {hold['id']: hold['reason'] for hold in record.result['holds']}
step('boundary frame held as uncertain', holds.get('synthetic-003') == 'uncertain_boundary', holds)
step('no-timezone frame held as missing time', holds.get('synthetic-004') == 'missing_time', holds)
step('report states candidates are not confirmed identity', 'not confirmed identity' in report)
step('report states nothing is released', 'Nothing is approved for printing or release' in report)
step('report contains no image element', '<img' not in report)
notes = {row['roll']: row['note'] for row in record.result['rows']}
step('roll 1 is marked done without candidates', 'no candidate frames' in notes.get(1, ''), notes)

# --- 6. isolation --------------------------------------------------------
r = clients['capture'].get(reverse('shoot:report', args=[session.pk, record.pk]))
step('photographer cannot open the studio report', r.status_code == 403, f'HTTP {r.status_code}')
clients['outsider'] = Client()
clients['outsider'].force_login(outsider)
r = clients['outsider'].get(studio_target)
step('other-school teacher cannot open the studio desk', r.status_code == 403, f'HTTP {r.status_code}')
r = clients['teacher'].get(studio_target)
step('class teacher cannot open the studio desk', r.status_code == 403, f'HTTP {r.status_code}')

print()
fails = [s for s in steps if not s[1]]
print(f'REHEARSAL RESULT: {len(steps) - len(fails)}/{len(steps)} steps passed')
for label, _, detail in fails:
    print(f'  FAILED: {label} :: {detail}')
connection.creation.destroy_test_db(old_config[1]['NAME'], verbosity=0)
django.test.utils.teardown_test_environment()
sys.exit(1 if fails else 0)
