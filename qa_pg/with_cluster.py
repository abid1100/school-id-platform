"""PostgreSQL diagnosis harness: start a private cluster, run one script, stop it.

Usage (from the project root):
    .venv/Scripts/python.exe -B qa_pg/with_cluster.py qa_pg/diagnose_parent_form.py
"""
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
BIN = Path('C:/Program Files/PostgreSQL/18/bin')
SCRATCH = Path.home()/'AppData/Local/hermes/cache/scratch'


def tool(name):
    return BIN / (name + ('.exe' if os.name == 'nt' else ''))


def main():
    target = sys.argv[1]
    extra = sys.argv[2:]
    SCRATCH.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith('PG')}
    env.update(DJANGO_SECRET_KEY=secrets.token_urlsafe(64), DJANGO_SETTINGS_MODULE='config.postgres',
               PYTHONUNBUFFERED='1', PYTHONDONTWRITEBYTECODE='1')
    scratch = Path(tempfile.mkdtemp(prefix='idcard-pg-run-', dir=str(SCRATCH)))
    data = scratch/'data'
    pwfile = scratch/'pw'
    admin_pw = secrets.token_urlsafe(40)

    def run(*cmd, **opts):
        return subprocess.run(cmd, cwd=ROOT, env=env, check=True, **opts)

    try:
        with pwfile.open('x', encoding='ascii') as handle:
            handle.write(admin_pw + '\n')
        run(tool('initdb'), '-D', data, '-U', 'isolated_admin', '-A', 'scram-sha-256',
            '--encoding=UTF8', '--locale=C', '--pwfile', pwfile)
        pwfile.unlink()
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        env.update(PGHOST='127.0.0.1', PGPORT=str(port), PGDATABASE='idcard_run',
                   PGUSER='idcard_app', PGPASSWORD=secrets.token_urlsafe(40))
        with (data/'postgresql.conf').open('a', encoding='ascii') as handle:
            handle.write(f"\nlisten_addresses = '127.0.0.1'\nport = {port}\nunix_socket_directories = ''\n"
                         "\nmax_connections = 200\n")
        run(tool('pg_ctl'), '-D', data, '-l', scratch/'server.log', '-w', 'start')
        with psycopg.connect(dbname='postgres', user='isolated_admin', password=admin_pw,
                             host='127.0.0.1', port=port, autocommit=True) as db:
            if not Path(db.execute('SHOW data_directory').fetchone()[0]).samefile(data):
                raise RuntimeError('Refusing to operate on an unexpected cluster')
            db.execute(sql.SQL('CREATE ROLE idcard_app LOGIN CREATEDB PASSWORD {}').format(sql.Literal(env['PGPASSWORD'])))
            db.execute('CREATE DATABASE idcard_run OWNER idcard_app')
            env['IDCARD_RUN_MARKER'] = secrets.token_hex(32)
            db.execute(sql.SQL('COMMENT ON DATABASE idcard_run IS {}').format(sql.Literal(env['IDCARD_RUN_MARKER'])))
        run(sys.executable, 'manage.py', 'migrate', '--noinput')
        result = subprocess.run([sys.executable, '-B', str(ROOT/target), *extra], cwd=ROOT, env=env)
        return result.returncode
    finally:
        if (data/'postmaster.pid').exists():
            try:
                run(tool('pg_ctl'), '-D', data, '-w', '-m', 'fast', 'stop')
            except subprocess.CalledProcessError:
                pass
        shutil.rmtree(scratch, ignore_errors=True)
        print('Removed private scratch cluster:', not scratch.exists(), flush=True)


if __name__ == '__main__':
    raise SystemExit(main())
