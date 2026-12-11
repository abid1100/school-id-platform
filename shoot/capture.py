import time

from django.db import transaction
from django.db.models import F
from django.http import Http404

from .models import CaptureEvent

Action = CaptureEvent.Action


class TapConflict(ValueError):
    pass


def clock_ms():
    return time.time_ns() // 1_000_000


def read_log(events):
    """Project the append-only tablet log; a Retake discards the previous window, not its events."""
    states, starts, windows = {}, {}, {}
    previous, clock_uncertain = None, False
    for event in events:
        clock_uncertain |= previous is not None and event.time_ms < previous
        previous = event.time_ms
        roll, action = event.roll, event.action
        if roll is None:
            continue
        states[roll] = action
        if action == Action.IN_PROCESS:
            starts[roll] = event.time_ms
        elif action == Action.DONE:
            start = starts.pop(roll, None)
            if start is not None and start < event.time_ms:
                windows[roll] = {'roll': roll, 'start_ms': start, 'end_ms': event.time_ms}
        elif action in (Action.ABSENT, Action.RETAKE):
            starts.pop(roll, None)
            windows.pop(roll, None)
    return states, windows, clock_uncertain


def available_actions(session, roll, state):
    if session.started_ms is None or session.ended_ms is not None:
        return ()
    if session.active_roll is not None:
        return (Action.DONE, Action.RETAKE) if session.active_roll == roll else ()
    if state == Action.DONE:
        return (Action.RETAKE,)
    if state in ('unlogged', Action.RETAKE):
        return (Action.IN_PROCESS, Action.ABSENT)
    return ()


def _matches(event, actor, action, roll, revision):
    return event and (event.actor_id, event.action, event.roll, event.revision) == (actor.pk, action, roll, revision + 1)


@transaction.atomic
def apply_tap(sessions, pk, actor, *, action, roll, token, revision):
    # Compare-and-set is the first statement inside the write transaction. SQLite
    # serializes writes, so stale tabs cannot both claim a revision or an active roll.
    changed = sessions.filter(pk=pk, revision=revision).update(revision=F('revision') + 1)
    session = sessions.filter(pk=pk).first()
    if session is None:
        raise Http404
    previous = session.events.filter(token=token).first()
    if not changed:
        if _matches(previous, actor, action, roll, revision):
            return
        raise TapConflict('Tablet state changed or this tap was already used. Review the latest log and try again.')
    if previous:
        raise TapConflict('This tap was already used. No event changed.')
    now = clock_ms()
    if action == Action.START and session.started_ms is None:
        session.started_ms = now
    elif action == Action.END and session.started_ms is not None and session.ended_ms is None and session.active_roll is None:
        session.ended_ms = now
    elif roll in session.roster:
        state = session.events.filter(roll=roll).order_by('-revision').values_list('action', flat=True).first() or 'unlogged'
        if action not in available_actions(session, roll, state):
            raise TapConflict('This action is not available for this roll. Finish the active roll first or refresh the tablet.')
        session.active_roll = roll if action == Action.IN_PROCESS else None
    else:
        raise TapConflict('This action is not available for the session or roster. No event changed.')
    session.save(update_fields=['started_ms', 'ended_ms', 'active_roll'])
    CaptureEvent.objects.create(session=session, actor=actor, action=action, roll=roll,
                                token=token, time_ms=now, revision=session.revision)


def build_report(session, frames):
    from shootmatch.engine import assign

    states, windows, clock_uncertain = read_log(session.events.all())
    clocked = [frame for frame in frames if frame['time_ms'] is not None]
    result = assign([] if clock_uncertain else list(windows.values()), clocked, tolerance_ms=0)
    candidates = {row['roll']: row['frames'] for row in result['rows']}
    rows = []
    for roll in session.roster:
        state = states.get(roll, 'unlogged')
        ids = candidates.get(roll, [])
        if state == Action.DONE:
            note = ('Hold: tablet clock order uncertain' if clock_uncertain else
                    'Hold: no usable tablet window' if roll not in windows else
                    'Timestamp candidates only' if ids else 'Hold: no candidate frames')
        else:
            note = {'unlogged': 'Hold: missing tablet event', Action.ABSENT: 'Absent — no candidate',
                    Action.RETAKE: 'Hold: retake pending'}.get(state, 'Hold: incomplete tablet event')
        rows.append({'roll': roll, 'state': state, 'frames': ids, 'note': note})
    holds = result['holds'] + [{'id': frame['id'], 'reason': 'missing_time'} for frame in frames if frame['time_ms'] is None]
    return {'rows': rows, 'holds': holds, 'clock_uncertain': clock_uncertain}
