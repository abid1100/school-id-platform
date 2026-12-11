"""Read one synthetic, pre-calibrated segment from stdin; emit a local review JSON."""
import json
import sys
from .engine import assign


MAX_BYTES = 2 * 1024 * 1024


def main():
    raw = sys.stdin.buffer.read(MAX_BYTES + 1)
    try:
        if len(raw) > MAX_BYTES:
            raise ValueError('segment exceeds 2 MiB limit')
        segment = json.loads(raw.decode('utf-8-sig'))
        if not isinstance(segment, dict) or not all(isinstance(segment.get(k),list) for k in ('windows','frames')):
            raise ValueError('expected one segment with windows and frames arrays')
        if set(segment) - {'windows','frames','tolerance_ms'}:
            raise ValueError('unexpected segment fields')
        result = assign(**segment)
    except (ValueError, RecursionError) as exc:
        print(f'Invalid capture segment: {exc}',file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=True, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
