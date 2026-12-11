"""Run the complete synthetic shoot in an isolated Edge browser; no real pupils.

Command: .venv/Scripts/python.exe -B qa/browser_smoke.py
"""
import json
import os
import secrets
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from contextlib import ExitStack
from wsgiref.simple_server import WSGIRequestHandler, make_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SCRATCH = Path.home()/'AppData/Local/hermes/cache/scratch'
os.environ.update(DJANGO_SETTINGS_MODULE='config.settings', TMPDIR=str(SCRATCH), TEMP=str(SCRATCH), TMP=str(SCRATCH), PYTHONDONTWRITEBYTECODE='1')
os.environ.setdefault('DJANGO_SECRET_KEY', secrets.token_hex(32))


class Quiet(WSGIRequestHandler):
    def log_message(self, *args):
        pass


with tempfile.TemporaryDirectory(dir=SCRATCH, prefix='synthetic-shoot-browser-') as tmp, ExitStack() as stack:
    db = Path(tmp)/'synthetic.sqlite3'
    from config import settings
    settings.SECRET_KEY = os.environ['DJANGO_SECRET_KEY']
    settings.DATABASES = {'default':{'ENGINE':'django.db.backends.sqlite3', 'NAME':str(db), 'TEST':{'NAME':':memory:'}}}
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
    for role in ('teacher','photographer','studio'):
        user = get_user_model().objects.get(username='north.'+role)
        keys[role] = secrets.token_urlsafe(30)
        user.set_password(keys[role]); user.save(update_fields=['password'])
    from schooldesk.models import Child
    Child.objects.create(section_id=1, roll=4, school_name='Synthetic rehearsal pupil')
    from shoot.models import ShootScope
    from operations.models import Assignment
    ops_user = get_user_model().objects.get(username='north.ops')
    capture = Assignment.objects.filter(lane='photographer').first()
    studio = Assignment.objects.filter(lane='studio').first()
    ShootScope.objects.create(section_id=1, capture_assignment=capture, studio_assignment=studio, configured_by=ops_user)
    server = make_server('127.0.0.1',0,StaticFilesHandler(get_wsgi_application()),handler_class=Quiet)
    thread = threading.Thread(target=server.serve_forever); thread.start()
    try:
        folder = Path(tmp)/'photos';folder.mkdir()
        from studio_import.example import write_example
        write_example(folder)
        manifest = Path(tmp)/'manifest.json'
        with manifest.open('w', encoding='utf8') as output:
            result = subprocess.run([sys.executable,'-B','-m','studio_import','--correction-ms','0',str(folder)],stdout=output,stderr=subprocess.PIPE,timeout=20,check=False)
        assert result.returncode == 0, result.stderr.decode('utf8','replace')
        env = dict(os.environ,TMP=tmp,TEMP=tmp,TMPDIR=tmp,QA_PLAYWRIGHT='')
        candidates=list((Path.home()/'AppData/Local/uv/cache/archive-v0').glob('*/playwright/driver/package/package.json'))
        if candidates:env['QA_PLAYWRIGHT']=str(candidates[0].parent)
        result=subprocess.run(['node',str(ROOT/'qa/shoot_browser.cjs')],input=json.dumps({'keys':keys,'port':server.server_port,'manifest':str(manifest)}),env=env,timeout=140,text=True,check=False)
    finally:
        server.shutdown();thread.join();server.server_close()
sys.exit(result.returncode)
