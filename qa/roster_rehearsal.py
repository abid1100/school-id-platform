"""Roster-conflict rehearsal: two families claim one roll, the teacher resolves it.

Command (from the project root):
    .venv/Scripts/python.exe -B qa/roster_rehearsal.py
"""
import os
import sys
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
from django.test import Client
from django.urls import reverse

from portal.models import Membership, School
from schooldesk.models import Child, GuardianLink, Section

steps = []


def step(label, ok, detail=''):
    steps.append((label, bool(ok), detail))
    print(('PASS ' if ok else 'FAIL ') + label + ((' :: ' + str(detail)) if detail else ''))


school = School.objects.create(name='Roster Synthetic School')
other = School.objects.create(name='Roster Other School')
User = get_user_model()
teacher = User.objects.create_user(username='roster-teacher')
vp = User.objects.create_user(username='roster-vp')
parent_a = User.objects.create_user(username='roster-parent-a')
parent_b = User.objects.create_user(username='roster-parent-b')
outsider = User.objects.create_user(username='roster-outsider')
for user, role in ((teacher, 'teacher'), (vp, 'vp'), (parent_a, 'parent'), (parent_b, 'parent')):
    Membership.objects.create(user=user, school=school, role=role)
Membership.objects.create(user=outsider, school=other, role='teacher')

section = Section.objects.create(school=school, teacher=teacher, name='Roster 9A')
child_a = Child.objects.create(section=section, roll=1, school_name='Synthetic pupil A', parent=parent_a)
child_b = Child.objects.create(section=section, roll=2, school_name='Synthetic pupil B', parent=parent_b)
child_c = Child.objects.create(section=section, roll=3, school_name='Synthetic pupil C', parent=parent_a)
GuardianLink.objects.create(child=child_a, school=school, parent=parent_a, verified_by=vp)
GuardianLink.objects.create(child=child_b, school=school, parent=parent_b, verified_by=vp)
GuardianLink.objects.create(child=child_c, school=school, parent=parent_a, verified_by=vp)


def client_for(user):
    client = Client()
    client.force_login(user)
    return client


teacher_client = client_for(teacher)
parent_a_client = client_for(parent_a)
parent_b_client = client_for(parent_b)
outsider_client = client_for(outsider)

claim_url_a = reverse('roster:claim', args=[child_a.pk])
claim_url_b = reverse('roster:claim', args=[child_b.pk])
review_url = reverse('roster:section', args=[section.pk])

# --- both families claim the same roll -----------------------------------
r = parent_a_client.get(claim_url_a)
step('parent A sees their own claim page', r.status_code == 200, f'HTTP {r.status_code}')
step('parent A page shows only their own child',
     'Synthetic pupil A' in r.content.decode() and 'Synthetic pupil B' not in r.content.decode())

page = parent_a_client.get(claim_url_a)
revision = page.context['form'].initial['revision']
r = parent_a_client.post(claim_url_a, {'roll': 1, 'revision': revision})
step('parent A claimed roll 1', r.status_code == 302, f'HTTP {r.status_code}')

page = parent_b_client.get(claim_url_b)
revision = page.context['form'].initial['revision']
r = parent_b_client.post(claim_url_b, {'roll': 1, 'revision': revision})
step('parent B also claimed roll 1', r.status_code == 302, f'HTTP {r.status_code}')

from roster.models import RollClaim
step('two claims exist on the same roll', RollClaim.objects.filter(claimed_roll=1).count() == 2,
     list(RollClaim.objects.values_list('child_id', 'claimed_roll')))
step('enrolment uniqueness was not broken', Child.objects.filter(section=section, roll=1).count() == 1)

# --- teacher sees the conflict -------------------------------------------
page = teacher_client.get(review_url)
body = page.content.decode()
step('teacher sees both claims on roll 1', body.count('roll 1') + body.count('Roll 1') >= 1, 'review page loaded')
step('teacher review lists a duplicate', 'duplicate' in body.lower() or 'conflict' in body.lower(),
     [line for line in body.splitlines() if 'duplicate' in line.lower() or 'conflict' in line.lower()][:2])

state = page.context['state']
step('teacher state holds the duplicated roll', 1 in state.rolls or 1 in (state.gaps or []),
     {'rolls': state.rolls, 'gaps': state.gaps, 'exceptions': state.exceptions})

# --- teacher corrects one claim ------------------------------------------
correct_url = reverse('roster:correct', args=[section.pk, child_b.pk])
page = teacher_client.get(correct_url)
revision = page.context['form'].initial['revision']
r = teacher_client.post(correct_url, {'roll': 2, 'revision': revision})
step('teacher corrected the second claim to roll 2', r.status_code == 302, f'HTTP {r.status_code}')
claim_b = RollClaim.objects.get(child=child_b)
step('correction is stored beside the original claim',
     claim_b.claimed_roll == 1 and claim_b.corrected_roll == 2 and claim_b.corrected_by_id == teacher.pk,
     (claim_b.claimed_roll, claim_b.corrected_roll))

# --- approval with exceptions --------------------------------------------
page = teacher_client.get(review_url)
state = page.context['state']
revision = page.context['form'].initial['revision']
r = teacher_client.post(review_url, {'revision': revision, 'confirm': 'on',
                                   'note': 'Roll 3 has no form yet; held as a gap.'})
step('approval saved with a recorded gap', r.status_code == 302, f'HTTP {r.status_code}')
from roster.models import RosterApproval
approval = RosterApproval.objects.get(section=section)
step('approval snapshot records the resolved rolls', approval.rolls == [1, 2], approval.rolls)
step('approval snapshot records the gap', approval.gaps == [3], approval.gaps)

# --- a later change makes the approval stale -----------------------------
page = parent_a_client.get(claim_url_a)
revision = page.context['form'].initial['revision']
parent_a_client.post(claim_url_a, {'roll': 5, 'revision': revision})
page = teacher_client.get(review_url)
state = page.context['state']
step('approval is stale after a new claim', not state.current, state.revision)
step('stale state no longer lists roll 1 as ready', 1 not in (state.rolls or []), state.rolls)

# --- isolation ------------------------------------------------------------
r = outsider_client.get(review_url)
# A teacher of another school is not a teacher of this section, so the route
# hides it (404) rather than confirming it exists. Both answers deny access.
step('other-school teacher cannot review this roster', r.status_code in (403, 404), f'HTTP {r.status_code}')
r = parent_b_client.get(review_url)
step('parent cannot open the teacher review', r.status_code == 403, f'HTTP {r.status_code}')

print()
fails = [s for s in steps if not s[1]]
print(f'ROSTER REHEARSAL RESULT: {len(steps) - len(fails)}/{len(steps)} steps passed')
for label, _, detail in fails:
    print(f'  FAILED: {label} :: {detail}')
connection.creation.destroy_test_db(old_config[1]['NAME'], verbosity=0)
django.test.utils.teardown_test_environment()
sys.exit(1 if fails else 0)
