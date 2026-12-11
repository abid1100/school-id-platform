# Local PostgreSQL verification

SQLite remains the default. From the project root in PowerShell, with PostgreSQL 18 binaries installed and the project virtual environment present:

```powershell
uv pip install --python .venv/Scripts/python.exe -r requirements-postgres.txt
.\.venv\Scripts\python.exe qa_pg/verify.py --bin 'C:/Program Files/PostgreSQL/18/bin' --scratch "$env:LOCALAPPDATA/hermes/cache/scratch"
```

Use a private scratch parent owned by the current user. The verifier creates **a new cluster on every run** rather than discovering or starting an installed database service. It uses SCRAM authentication, random passwords, a temporary Django key, IPv4 loopback and an OS-selected port. After confirming the server's data directory, it creates a non-superuser database owner with `CREATEDB` so Django can create and drop its test database. It runs system and migration checks, applies migrations, runs `seed_demo` twice and compares domain/user row counts, then runs unlabeled `manage.py test`. The concurrent enrollment test uses two independent transactions; on SQLite it is skipped. The verifier stops its own server and removes its generated directory, including on normal test failure. It never registers a service.

For an independently provisioned **disposable** database, `--settings=config.postgres` or `DJANGO_SETTINGS_MODULE=config.postgres` opts Django in. Explicitly set all five connection variables: `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`. Inject secrets per process; don't commit them or pass them as command-line arguments. A normal `manage.py` invocation without this settings override continues to use `config.settings`. Do not point the seed or test runner at a shared database. This is a local compatibility check, not a deployment guide or a row-level security assessment.
## Recorded verification

PostgreSQL **18.7**, Django **5.2.19**, psycopg **3.3.9**, Python **3.11.16**, Windows. This working directory had no Git metadata. The verifier fingerprinted the same 71 Python/template source files before and after the passing run: `38fd5816c5d2fb5cc2049c32362ae4a58a5560cb848d769966d675b6430bf075` (SHA-256; scope defined in `qa_pg/verify.py`). Later edits require another run.

- Django system check: no issues. No model/migration drift or pending migrations. `orders.0002_cashreceipt` and `schooldesk.0002_child_form_version_guardianlink` both applied on a fresh database.
- Two `seed_demo` runs had identical counts, including 2 schools, 16 users, 16 memberships, 4 sections and 4 children.
- Unlabeled `manage.py test --noinput`: **26/26 passed** in 5.472 s, including the two-connection roll uniqueness check. The earlier moved-teacher visibility failure passed on this snapshot. The SQLite browser harness was not part of this PostgreSQL run.
- Django destroyed the test database. `pg_ctl` confirmed server shutdown; the verifier confirmed the scratch cluster directory was removed.
