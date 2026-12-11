"""Diagnose one parent form GET/POST round trip on the current settings.

Usage: .venv/Scripts/python.exe -B qa_pg/diagnose_parent_form.py
"""
import os
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
sys.path.insert(0, str(ROOT))
os.environ.update(DJANGO_SETTINGS_MODULE='config.postgres', DJANGO_SECRET_KEY=secrets.token_urlsafe(64),
                  PYTHONDONTWRITEBYTECODE='1')

import django
django.setup()
from django.conf import settings
if 'testserver' not in settings.ALLOWED_HOSTS:
    settings.ALLOWED_HOSTS.append('testserver')
print('live hosts:', settings.ALLOWED_HOSTS)

from django.test import Client as DjangoClient

class VerboseClient(DjangoClient):
    def _handle_exception(self, exc):
        raise exc

    def store_exc_info(self, **kwargs):
        super().store_exc_info(**kwargs)
        import traceback
        traceback.print_exc()

print('DEBUG at setup:', settings.DEBUG, 'ALLOWED_HOSTS:', settings.ALLOWED_HOSTS)
print('ALLOWED_HOSTS module value:', getattr(__import__('config.postgres', fromlist=['ALLOWED_HOSTS']), 'ALLOWED_HOSTS', None))

from django.contrib.auth import get_user_model
from django.test import Client
from django.urls import reverse

from portal.models import Membership, School
from schooldesk.models import Child, GuardianLink, Section

school = School.objects.create(name='Diag Synthetic School')
User = get_user_model()
teacher = User.objects.create_user(username='diag-teacher')
parent = User.objects.create_user(username='diag-parent')
Membership.objects.create(user=teacher, school=school, role='teacher')
Membership.objects.create(user=parent, school=school, role='parent')
section = Section.objects.create(school=school, teacher=teacher, name='Diag 9A')
child = Child.objects.create(section=section, roll=1, school_name='Diag pupil', parent=parent)
GuardianLink.objects.create(child=child, school=school, parent=parent, verified_by=teacher)

client = VerboseClient()
client.raise_request_exception = True
client.force_login(parent)
url = reverse('schooldesk:child', args=[child.pk])
response = client.get(url)
print('GET status', response.status_code, 'final url', response.get('Location', ''))
print('GET body (first 800 chars):', response.content.decode('utf8', 'replace')[:800])
print('context is None:', response.context is None)
if response.context is not None:
    print('context keys', sorted(response.context.keys()))
    print('child form_version', response.context['child'].form_version)
post = client.post(url, {'version': child.form_version, 'printed_name': 'Diag pupil', 'id_consent': 'on'})
print('POST status', post.status_code, 'Location', post.get('Location', ''))
if post.status_code == 200:
    print('form errors', post.context['form'].errors if post.context else None)
