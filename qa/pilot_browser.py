"""Run from project root: .venv/Scripts/python.exe -B qa/pilot_browser.py"""
import json
import os
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path
from socketserver import ThreadingMixIn
from threading import Thread
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'docs/build-1128/pilot-browser'
SCRATCH = Path.home() / 'AppData/Local/hermes/cache/scratch'
sys.path.insert(0, str(ROOT))


class Quiet(WSGIRequestHandler):
    def log_message(self, *args):
        pass


class Server(ThreadingMixIn, WSGIServer):
    pass


def run(tmp):
    os.environ.update(DJANGO_SETTINGS_MODULE='config.settings', DJANGO_SECRET_KEY=secrets.token_hex(32),
                      SCHOOL_DESK_DEBUG='0', TMP=str(tmp), TEMP=str(tmp), TMPDIR=str(tmp))
    from config import settings as project_settings
    db = tmp / 'synthetic.sqlite3'
    project_settings.DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': str(db)}}
    import django
    django.setup()
    from django.conf import settings
    from django.contrib.auth import get_user_model
    from django.contrib.staticfiles.handlers import StaticFilesHandler
    from django.core.management import call_command
    from django.core.wsgi import get_wsgi_application
    from django.db import connections
    from django.test import Client
    from operations.models import PilotCheck, PilotSupersession
    from portal.models import School, Membership
    env = os.environ.copy()
    if 'QA_PLAYWRIGHT' not in env:
        cached = sorted((Path.home()/'AppData/Local/uv/cache/archive-v0').glob('*/playwright/driver/package/package.json'))
        if cached:
            env['QA_PLAYWRIGHT'] = str(cached[0].parent)
    try:
        assert Path(connections['default'].settings_dict['NAME']).resolve() == db.resolve() and not db.exists()
        call_command('migrate', interactive=False, verbosity=0)
        tenants = {}
        for label in ['A', 'B']:
            school = School.objects.create(name='Synthetic School ' + label)
            user = get_user_model().objects.create_user(username='synthetic.ops.' + label, password=None)
            Membership.objects.create(user=user, school=school, role='ops')
            client = Client()
            client.force_login(user)
            tenants[label] = dict(school=school.pk, session=client.cookies[settings.SESSION_COOKIE_NAME].value)
        with make_server('127.0.0.1', 0, StaticFilesHandler(get_wsgi_application()),
                         server_class=Server, handler_class=Quiet) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                args = dict(tenants=tenants, port=server.server_port, cookie=settings.SESSION_COOKIE_NAME, out=str(OUT))
                proc = subprocess.run(['node', str(ROOT/'qa/pilot_browser.cjs')], input=json.dumps(args),
                                      capture_output=True, text=True, encoding='utf-8', env=env, timeout=120)
            finally:
                server.shutdown()
                thread.join()
        if not proc.stdout.strip():
            raise RuntimeError('Browser runner produced no JSON: ' + proc.stderr.splitlines()[0][:250] if proc.stderr else 'Browser runner produced no JSON')
        report = json.loads(proc.stdout)
        checks = list(PilotCheck.objects.values('school_id', 'kind', 'data', 'proof'))
        superseded = list(PilotSupersession.objects.values_list('pilot_check__proof', flat=True))
        report['database'] = dict(records=len(checks), supersessions=len(superseded))
        ok = (len(checks) == 1 and checks[0]['school_id'] == tenants['A']['school'] and checks[0]['kind'] == 'forms'
              and checks[0]['data'] == dict(attempt=1, expected=1, units=1, duplicate=True)
              and superseded == [checks[0]['proof']] and str(checks[0]['proof']) == report.get('proof'))
        if not ok:
            report['issues'].append('Disposable DB did not contain exactly the one expected forms record and its supersession')
        if proc.returncode and not report['issues']:
            report['issues'].append('Browser process exit: ' + str(proc.returncode))
        return report
    finally:
        connections.close_all()


if __name__ == '__main__':
    SCRATCH.mkdir(parents=True, exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='pilot-browser-', dir=SCRATCH) as directory:
        report = run(Path(directory))
    report['fixtureRemoved'] = not Path(directory).exists()
    report['status'] = 'PASS' if not report['issues'] and report['fixtureRemoved'] else 'FAIL'
    (OUT/'results.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    print(report['status'], OUT/'results.json', *report['issues'], sep='\n')
    sys.exit(report['status'] != 'PASS')
