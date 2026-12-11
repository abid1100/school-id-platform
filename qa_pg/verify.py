"""Run from the project venv. See docs/POSTGRES_LOCAL.md."""
import argparse
import hashlib
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]


def fingerprint():
    digest = hashlib.sha256()
    files = list(ROOT.glob('*.py'))
    for folder in ('config', 'portal', 'operations', 'schooldesk', 'orders', 'qa_pg', 'templates'):
        files.extend(p for p in (ROOT / folder).rglob('*') if p.suffix in {'.py', '.html'})
    for path in sorted(files):
        digest.update(path.relative_to(ROOT).as_posix().encode() + b'\0' + hashlib.sha256(path.read_bytes()).digest())
    print(f'{len(files)} Python/template sources: {digest.hexdigest()}', flush=True)
    return digest.digest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bin', type=Path, required=True)
    parser.add_argument('--scratch', type=Path, required=True)
    args = parser.parse_args()
    args.scratch.mkdir(parents=True, exist_ok=True)
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith('PG')}
    def run(*cmd, **opts):
        return subprocess.run(cmd, cwd=ROOT, env=env, check=True, **opts)
    def tool(name):
        return args.bin / (name + ('.exe' if os.name == 'nt' else ''))
    version = run(tool('postgres'), '--version', capture_output=True, text=True).stdout.strip()
    if not version.split()[-1].startswith('18.'):
        raise RuntimeError('PostgreSQL 18 binaries required')
    print(version, flush=True)
    scratch = Path(tempfile.mkdtemp(prefix='idcard-pg-', dir=args.scratch.resolve()))
    data = scratch / 'data'
    pw = scratch / 'pw'
    admin_pw = secrets.token_urlsafe(40)
    env.update(PGHOST='127.0.0.1', PGDATABASE='idcard_verify', PGUSER='idcard_app',
               PGPASSWORD=secrets.token_urlsafe(40), DJANGO_SECRET_KEY=secrets.token_urlsafe(64),
               DJANGO_SETTINGS_MODULE='config.postgres', PYTHONUNBUFFERED='1')
    def manage(*cmd, **opts):
        return run(sys.executable, 'manage.py', *cmd, **opts)
    try:
        with pw.open('x', encoding='ascii') as f:
            f.write(admin_pw + '\n')
        run(tool('initdb'), '-D', data, '-U', 'isolated_admin', '-A', 'scram-sha-256',
            '--encoding=UTF8', '--locale=C', '--pwfile', pw)
        pw.unlink()
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            env['PGPORT'] = str(sock.getsockname()[1])
        with (data / 'postgresql.conf').open('a', encoding='ascii') as f:
            f.write(f"\nlisten_addresses = '127.0.0.1'\nport = {env['PGPORT']}\nunix_socket_directories = ''\n")
        try:
            run(tool('pg_ctl'), '-D', data, '-l', scratch / 'server.log', '-w', 'start')
        except subprocess.CalledProcessError:
            print((scratch / 'server.log').read_text(errors='replace'), file=sys.stderr)
            raise
        with psycopg.connect(dbname='postgres', user='isolated_admin', password=admin_pw,
                             host='127.0.0.1', port=env['PGPORT'], autocommit=True) as db:
            if not Path(db.execute('SHOW data_directory').fetchone()[0]).samefile(data):
                raise RuntimeError('Refusing to operate on unexpected cluster')
            print('Verified private data_directory, loopback port', env['PGPORT'], flush=True)
            db.execute(sql.SQL('CREATE ROLE idcard_app LOGIN CREATEDB PASSWORD {}').format(sql.Literal(env['PGPASSWORD'])))
            db.execute('CREATE DATABASE idcard_verify OWNER idcard_app')
        before = fingerprint()
        manage('check', '--database', 'default')
        manage('makemigrations', '--check', '--dry-run')
        manage('migrate', '--noinput')
        manage('migrate', '--check')
        counts = "from django.apps import apps; print({m._meta.label: m.objects.count() for m in apps.get_models() if m._meta.app_label in ('portal','schooldesk','operations','orders') or m._meta.label=='auth.User'})"
        def seed():
            manage('seed_demo')
            result = manage('shell', '-c', counts, capture_output=True, text=True).stdout.strip()
            print(result, flush=True)
            return result
        if seed() != seed():
            raise RuntimeError('Row counts changed after repeating seed')
        manage('test', '--noinput')
        if before != fingerprint():
            raise RuntimeError('Source changed during verification; rerun')
    finally:
        if (data / 'postmaster.pid').exists():
            run(tool('pg_ctl'), '-D', data, '-w', '-m', 'fast', 'stop')
        shutil.rmtree(scratch)
        print('Removed private scratch cluster:', not scratch.exists(), flush=True)


if __name__ == '__main__':
    main()
