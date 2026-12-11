"""PostgreSQL load probe on a private temporary cluster (never the installed service).

Creates its own PostgreSQL 18 cluster in Hermes scratch, migrates the synthetic
schema, then drives N simultaneous family form submissions through Django and
reports acknowledgement latency plus correctness.

Usage (from the project root):
    .venv/Scripts/python.exe -B qa_pg/load_probe.py --users 1000 --workers 40
"""
import argparse
import json
import os
import secrets
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
BIN = Path('C:/Program Files/PostgreSQL/18/bin')
SCRATCH = Path.home()/'AppData/Local/hermes/cache/scratch'


def tool(name):
    return BIN / (name + ('.exe' if os.name == 'nt' else ''))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--users', type=int, default=1000)
    parser.add_argument('--workers', type=int, default=40)
    parser.add_argument('--port', type=int, default=0)
    args = parser.parse_args()
    SCRATCH.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith('PG')}
    env.update(DJANGO_SECRET_KEY=secrets.token_urlsafe(64), DJANGO_SETTINGS_MODULE='config.postgres',
               PYTHONUNBUFFERED='1', PYTHONDONTWRITEBYTECODE='1')
    scratch = Path(tempfile.mkdtemp(prefix='idcard-load-pg-', dir=str(SCRATCH)))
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
        if args.port:
            port = args.port
        else:
            with socket.socket() as sock:
                sock.bind(('127.0.0.1', 0))
                port = sock.getsockname()[1]
        env.update(PGHOST='127.0.0.1', PGPORT=str(port), PGDATABASE='idcard_load',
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
            db.execute('CREATE DATABASE idcard_load OWNER idcard_app')
            env['IDCARD_DISPOSABLE_MARKER'] = secrets.token_hex(32)
            db.execute(sql.SQL('COMMENT ON DATABASE idcard_load IS {}').format(sql.Literal(env['IDCARD_DISPOSABLE_MARKER'])))
        run(sys.executable, 'manage.py', 'migrate', '--noinput')
        probe = subprocess.run([sys.executable, '-B', str(ROOT/'qa'/'load_probe_v2.py'),
                                '--users', str(args.users), '--workers', str(args.workers),
                                '--engine', 'postgres'], cwd=ROOT, env=env, capture_output=True, text=True, timeout=1800)
        print(probe.stdout)
        if probe.stderr.strip():
            print(probe.stderr[-2000:], file=sys.stderr)
        return probe.returncode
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
