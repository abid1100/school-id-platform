"""Record the full local HTTP benchmark, including teardown and demo integrity."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]

def demo_digest():
    return hashlib.sha256((ROOT / 'db.sqlite3').read_bytes()).hexdigest()

def main():
    baseline = demo_digest()
    cmd = [sys.executable, '-B', 'qa_pg/with_cluster.py', 'qa_pg/http_restart.py', '--families', '1000', '--workers', '8']
    result = None
    removed = False
    with subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True) as proc:
        for line in proc.stdout:
            print(line, end='', flush=True)
            if line.startswith('HTTP_RESTART_RESULT '):
                result = json.loads(line.split(' ', 1)[1])
            if line.strip() == 'Removed private scratch cluster: True':
                removed = True
        code = proc.wait()
    result = result or {'passed':False, 'reason':'no HTTP summary produced'}
    result.update(exit_code=code, cluster_removed=removed, demo_unchanged=baseline==demo_digest())
    out = ROOT/'docs/build-1128/http-restart-1000.json'
    out.write_text(json.dumps(result,indent=2)+'\n', encoding='utf-8')
    success = result['passed'] and removed and result['demo_unchanged'] and code == 0
    print('Evidence:',out,'PASS' if success else 'FAIL',flush=True)
    return 0 if success else 1

if __name__=='__main__':
    raise SystemExit(main())
