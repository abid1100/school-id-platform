from pathlib import Path
from secrets import token_urlsafe
import os

def load(base):
    if key := os.environ.get('DJANGO_SECRET_KEY'): return key
    path = Path(base) / '.local-key'
    if not path.exists():
        try:
            with path.open('x', encoding='ascii') as f: f.write(token_urlsafe(64))
        except FileExistsError: pass
    key = path.read_text(encoding='ascii').strip()
    if len(key) < 50: raise RuntimeError('Local session key is invalid')
    return key
