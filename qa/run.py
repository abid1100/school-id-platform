"""From the project root: .venv/Scripts/python -B qa/run.py"""
import json, os, secrets, subprocess, sys, tempfile, threading
from pathlib import Path
from wsgiref.simple_server import make_server, WSGIRequestHandler
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings'
from django.conf import settings
import django
from django.contrib.staticfiles.handlers import StaticFilesHandler
from django.core.wsgi import get_wsgi_application
from django.core.management import call_command
from django.db import connections

class Quiet(WSGIRequestHandler):
    def log_message(self, *args): pass

scratch = Path.home() / 'AppData/Local/hermes/cache/scratch'
scratch.mkdir(parents=True, exist_ok=True)
from contextlib import ExitStack
with tempfile.TemporaryDirectory(dir=scratch) as tmp, ExitStack() as cleanup:
    cleanup.callback(connections.close_all)
    if '--models-only' in sys.argv:
        settings.MIGRATION_MODULES = {app: None for app in ('orders','portal','schooldesk','operations')}
    db = Path(tmp) / 'synthetic.sqlite3'
    settings.DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': str(db)}}
    settings.SECRET_KEY = secrets.token_hex(32)
    django.setup()
    assert Path(connections['default'].settings_dict['NAME']) == db and not db.exists()
    call_command('migrate', verbosity=0, interactive=False, run_syncdb='--models-only' in sys.argv)
    call_command('seed_demo', verbosity=0)
    from django.contrib.auth import get_user_model
    from portal.access import LANDINGS
    keys = {}
    for role in LANDINGS:
        account = get_user_model().objects.get(username='north.' + role)
        keys[role] = secrets.token_urlsafe(30)
        account.set_password(keys[role]); account.save(update_fields=['password'])
    server = make_server('127.0.0.1', 0, StaticFilesHandler(get_wsgi_application()), handler_class=Quiet)
    t = threading.Thread(target=server.serve_forever); t.start()
    try:
        env = dict(os.environ, TMP=tmp, TEMP=tmp, TMPDIR=tmp, DEBUG='', PWDEBUG='0')
        if not env.get('QA_PLAYWRIGHT'):
            candidates = list((Path.home()/'AppData/Local/uv/cache/archive-v0').glob('*/playwright/driver/package/package.json'))
            if candidates: env['QA_PLAYWRIGHT'] = str(candidates[0].parent)
        result = subprocess.run(['node', str(ROOT/'qa/browser.cjs')], input=json.dumps({'keys':keys,'roles':list(LANDINGS),'port':server.server_port}), text=True, env=env, timeout=240)
    finally:
        server.shutdown(); t.join(); server.server_close(); connections.close_all()
print('Loopback listener closed; temporary SQLite and browser profile removed.')
sys.exit(result.returncode)
