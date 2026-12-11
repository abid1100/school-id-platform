import hashlib
import json
from uuid import uuid4

from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from portal.access import require_role
from roster.state import RosterState, lock_section, revision_for, section_write, teacher_sections

from .capture import Action, TapConflict, apply_tap, available_actions, build_report, read_log
from .forms import MAX_ROLLS, ManifestForm, PrepareForm, ScopeForm, TapForm
from .manifest import MAX_BYTES, ManifestError, parse_manifest
from .models import Manifest, ShootScope, ShootSession
from .scope import scopes_for, sessions_for


def posted(request):
    return request.POST if request.method == 'POST' else None


@require_role('ops')
@require_http_methods(['GET', 'POST'])
def scope_list(request):
    form = ScopeForm(posted(request), school=request.membership.school)
    if form.is_valid():
        ShootScope.objects.get_or_create(**form.cleaned_data, defaults={'configured_by': request.user})
        return redirect('shoot:scope_list')
    return render(request, 'shoot/ops.html', {'form': form, 'scopes': scopes_for(request).order_by('section__name', 'pk')},
                  status=400 if form.is_bound else 200)


@require_role('teacher')
@require_safe
def teacher_list(request):
    return render(request, 'shoot/teacher.html', {'scopes': scopes_for(request).order_by('section__name', 'pk')})


@require_role('teacher')
@require_http_methods(['GET', 'POST'])
@section_write
def prepare(request, pk):
    scopes = scopes_for(request).filter(pk=pk)
    if request.method == 'POST':
        lock_section(teacher_sections(request).filter(pk__in=scopes.order_by().values('section_id')))
    scope = get_object_or_404(scopes)
    state = RosterState(scope.section)
    if state.current:
        rolls = state.approval.rolls
    elif state.managed:
        rolls = None
    else:
        rolls = [row.child.roll for row in state.rows]
    revision = revision_for(scope.pk, state.revision)
    form = PrepareForm(posted(request), class_rolls=rolls, class_revision=revision,
                       require_revision=state.managed, initial={'roster_revision': revision})
    status = 400 if form.is_bound else 200
    if form.is_valid():
        _, created = ShootSession.objects.get_or_create(scope=scope, ended_ms=None, defaults={
            'prepared_by': request.user, 'roster': form.cleaned_data['roster'], 'roster_source': form.cleaned_data['roster_source'],
        })
        if created:
            return redirect('shoot:prepare', pk=pk)
        form.add_error(None, 'This scope already has an unfinished rehearsal. No roster was changed.')
        status = 409
    elif form.stale_class:
        status = 409
    rolls = rolls or []
    return render(request, 'shoot/prepare.html', {'scope': scope, 'form': form, 'state': state, 'rolls': rolls[:MAX_ROLLS],
                  'too_many': len(rolls) > MAX_ROLLS, 'sessions': ShootSession.objects.filter(scope=scope).order_by('-pk')}, status=status)


@require_role('photographer')
@require_safe
def capture_list(request):
    return render(request, 'shoot/sessions.html', {'sessions': sessions_for(request, 'photographer').order_by('-pk'), 'studio': False})


@require_role('studio')
@require_safe
def studio_list(request):
    return render(request, 'shoot/sessions.html', {'sessions': sessions_for(request, 'studio').order_by('-pk'), 'studio': True})


def capture_page(request, session, error=None, status=200):
    events = list(session.events.all())
    states, _, clock_uncertain = read_log(events)
    rows = []
    for roll in session.roster:
        state = states.get(roll, 'unlogged')
        rows.append({'roll': roll, 'state': Action(state).label if state != 'unlogged' else 'Not logged',
                     'actions': [{'value': action, 'label': action.label, 'token': uuid4()}
                                 for action in available_actions(session, roll, state)]})
    head = None
    if session.started_ms is None:
        head = Action.START
    elif session.ended_ms is None and session.active_roll is None:
        head = Action.END
    return render(request, 'shoot/capture.html', {'session': session, 'rows': rows, 'events': events, 'error': error,
                  'head': {'value': head, 'label': head.label, 'token': uuid4()} if head else None,
                  'clock_uncertain': clock_uncertain}, status=status)


@require_role('photographer')
@require_safe
def capture_session(request, pk):
    return capture_page(request, get_object_or_404(sessions_for(request, 'photographer'), pk=pk))


@require_role('photographer')
@require_POST
def tap(request, pk):
    sessions = sessions_for(request, 'photographer')
    session = get_object_or_404(sessions, pk=pk)
    form = TapForm(request.POST)
    if not form.is_valid():
        return capture_page(request, session, 'Invalid tablet tap. No event changed.', status=400)
    try:
        apply_tap(sessions, pk, request.user, **form.cleaned_data)
    except TapConflict as exc:
        return capture_page(request, get_object_or_404(sessions, pk=pk), str(exc), status=409)
    return redirect('shoot:capture_session', pk=pk)


@require_role('studio')
@require_http_methods(['GET', 'POST'])
def studio_session(request, pk):
    sessions = sessions_for(request, 'studio')
    session = get_object_or_404(sessions, pk=pk)
    form = ManifestForm(posted(request), request.FILES if request.method == 'POST' else None)
    status = 200
    if form.is_bound:
        status = 400
        if session.ended_ms is None:
            form.add_error(None, 'End the tablet session before uploading a manifest.')
            status = 409
        elif form.is_valid():
            if sum(len(files) for _, files in request.FILES.lists()) != 1:
                form.add_error('manifest', 'Upload exactly one synthetic manifest.')
            else:
                try:
                    frames = parse_manifest(form.cleaned_data['manifest'].read(MAX_BYTES + 1), form.cleaned_data['format'], session.pk)
                    digest = hashlib.sha256(json.dumps(frames, separators=(',', ':')).encode('utf-8')).hexdigest()
                    existing = session.manifests.filter(digest=digest).first()
                    if existing is not None:
                        return redirect('shoot:report', pk=pk, report_pk=existing.pk)
                    result = build_report(session, [{'id':r['id'],'time_ms':r['time_ms']} for r in frames])
                    if frames and 'set' in frames[0]:
                        rolls={key:row['roll'] for row in result['rows'] for key in row['frames']}; grouped={}
                        for frame in frames:grouped.setdefault(frame['set'],[]).append(frame['id'])
                        result['reviewed_sets']=[{'number':g,'frames':ids,'conflict':g is None or None in {rolls.get(i) for i in ids} or len({rolls.get(i) for i in ids})!=1 or any(rolls.get(j)==rolls.get(ids[0]) for other,others in grouped.items() if other!=g for j in others)} for g,ids in grouped.items()]
                except ManifestError as exc:
                    form.add_error('manifest', str(exc))
                except ModuleNotFoundError as exc:
                    if exc.name not in ('shootmatch', 'shootmatch.engine'):
                        raise
                    form.add_error(None, 'The timestamp matcher is unavailable. No report was saved.')
                    status = 503
                except ValueError:
                    form.add_error(None, 'The matcher rejected this rehearsal timing. No report was saved.')
                    status = 409
                else:
                    session = get_object_or_404(sessions, pk=pk)
                    record, _ = Manifest.objects.get_or_create(session=session, digest=digest, defaults={
                        'actor': request.user, 'frames': frames, 'result': result,
                    })
                    return redirect('shoot:report', pk=pk, report_pk=record.pk)
    windows, clock_uncertain = [], False
    if session.ended_ms is not None:
        _, by_roll, clock_uncertain = read_log(session.events.all())
        if not clock_uncertain:
            windows = sorted(by_roll.values(), key=lambda window: window['start_ms'])
    return render(request, 'shoot/studio.html', {'session': session, 'form': form, 'windows': windows,
                  'clock_uncertain': clock_uncertain, 'manifests': session.manifests.order_by('-pk')}, status=status)


@require_role('studio')
@require_safe
def report(request, pk, report_pk):
    session = get_object_or_404(sessions_for(request, 'studio'), pk=pk, ended_ms__isnull=False)
    record = get_object_or_404(session.manifests, pk=report_pk)
    return render(request, 'shoot/report.html', {'session': session, 'record': record})
