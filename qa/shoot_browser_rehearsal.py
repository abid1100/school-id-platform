"""Browser rehearsal of the synthetic shoot workflow (no real pupils).

Command (from the project root):
    .venv/Scripts/python.exe -B qa/shoot_browser_rehearsal.py

Runs the teacher -> photographer -> studio path in headless Microsoft Edge
against an isolated temporary SQLite database and a local loopback server.
"""
import json
import os
import secrets
import subprocess
import sys
import tempfile
import threading
from contextlib import ExitStack
from pathlib import Path
from wsgiref.simple_server import WSGIRequestHandler, make_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SCRATCH = Path.home()/'AppData/Local/hermes/cache/scratch'
SCRATCH.mkdir(parents=True, exist_ok=True)
os.environ.update(DJANGO_SETTINGS_MODULE='config.settings', TMPDIR=str(SCRATCH), TEMP=str(SCRATCH),
                  TMP=str(SCRATCH), PYTHONDONTWRITEBYTECODE='1', DJANGO_SECRET_KEY=secrets.token_hex(32))


class Quiet(WSGIRequestHandler):
    def log_message(self, *args):
        pass


with tempfile.TemporaryDirectory(dir=SCRATCH, prefix='shoot-browser-') as tmp, ExitStack() as stack:
    db = Path(tmp)/'synthetic.sqlite3'
    from config import settings
    settings.SECRET_KEY = os.environ['DJANGO_SECRET_KEY']
    settings.DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': str(db)}}
    import django
    django.setup()
    from django.contrib.staticfiles.handlers import StaticFilesHandler
    from django.core.wsgi import get_wsgi_application
    from django.core.management import call_command
    from django.db import connections
    stack.callback(connections.close_all)
    call_command('migrate', verbosity=0, interactive=False)
    call_command('seed_demo', verbosity=0)

    from django.contrib.auth import get_user_model
    keys = {}
    for role in ('teacher', 'photographer', 'studio'):
        user = get_user_model().objects.get(username='north.' + role)
        keys[role] = secrets.token_urlsafe(30)
        user.set_password(keys[role])
        user.save(update_fields=['password'])

    # One section, one approved teacher, and the paired capture/studio assignments.
    from portal.models import Membership
    from schooldesk.models import Child, Section
    from operations.models import Assignment
    from shoot.models import ShootScope
    teacher = get_user_model().objects.get(username='north.teacher')
    north = Membership.objects.filter(user=teacher, role='teacher').first().school
    section = Section.objects.filter(school=north, name='Demo 9A').first()
    Child.objects.create(section=section, roll=4, school_name='Synthetic rehearsal pupil')
    capture = Assignment.objects.filter(school=north, lane='photographer').first()
    studio = Assignment.objects.filter(school=north, lane='studio').first()
    ShootScope.objects.create(section=section, capture_assignment=capture, studio_assignment=studio,
                               configured_by=get_user_model().objects.get(username='north.ops'))

    server = make_server('127.0.0.1', 0, StaticFilesHandler(get_wsgi_application()), handler_class=Quiet)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp)
        if not env.get('QA_PLAYWRIGHT'):
            candidates = list((Path.home()/'AppData/Local/uv/cache/archive-v0').glob('*/playwright/driver/package/package.json'))
            if candidates:
                env['QA_PLAYWRIGHT'] = str(candidates[0].parent)
        result = subprocess.run(['node', str(ROOT/'qa/shoot_browser_v2.cjs')],
                                input=json.dumps({'keys': keys, 'port': server.server_port}),
                                env=env, timeout=180, text=True, check=False)
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
sys.exit(result.returncode)
