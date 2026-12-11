"""Timestamp-only candidate assignment for ONE validated school/class/camera segment.

The caller owns scope, consent, clock calibration and retained uncertainty. All
numbers are integer milliseconds on one time axis. Never infer missing rolls
from file counts or filename order; do not claim identity from this operation.
"""
from bisect import bisect_right


def _integer(value, name):
    if type(value) is not int:
        raise ValueError(f'{name} must be an integer')
    return value


def assign(windows, frames, tolerance_ms=0):
    """Group frames strictly inside unambiguous windows; quarantine everything else.

    Touching windows are allowed; exact endpoints are always uncertain. Positive
    overlap is an invalid session, not a chance to choose a nearest roll. Preserve
    original input order on timestamp ties. Return a fresh, deterministic result.
    """
    margin = _integer(tolerance_ms, 'tolerance_ms')
    if margin < 0:
        raise ValueError('negative tolerance')
    spans = []
    for window in windows:
        if not isinstance(window, dict):
            raise ValueError('invalid window')
        roll = _integer(window.get('roll'), 'roll')
        start = _integer(window.get('start_ms'), 'start_ms')
        end = _integer(window.get('end_ms'), 'end_ms')
        if roll < 1 or end <= start:
            raise ValueError('invalid roll or empty window')
        spans.append((start, end, roll))
    spans.sort()
    if any(left[1] > right[0] for left, right in zip(spans, spans[1:])):
        raise ValueError('overlapping capture windows')
    starts = [s for s, _, _ in spans]
    grouped = {roll: [] for _, _, roll in spans}
    holds, clocked, seen = [], [], set()
    for frame in frames:
        if not isinstance(frame, dict):
            raise ValueError('invalid frame')
        key = frame.get('id')
        if not isinstance(key, str) or not key.strip() or key in seen:
            raise ValueError('missing or repeated frame ID')
        seen.add(key)
        clocked.append((_integer(frame.get('time_ms'), 'time_ms'), key))
    for at, key in sorted(clocked, key=lambda record: record[0]):
        i = bisect_right(starts, at) - 1
        if i >= 0:
            start, end, roll = spans[i]
            if start < at - margin and at + margin < end:
                grouped[roll].append(key)
                continue
        near_prior = i >= 0 and at - margin <= spans[i][1]
        near_next = i+1 < len(spans) and at + margin >= spans[i+1][0]
        holds.append({'id':key, 'reason':'uncertain_boundary' if near_prior or near_next else 'outside_window'})
    return {'rows':[{'roll':r, 'frames':grouped[r]} for r in sorted(grouped)], 'holds':holds}
