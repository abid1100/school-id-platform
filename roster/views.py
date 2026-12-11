from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from portal.access import require_role
from schooldesk.models import Section
from schooldesk.views import linked

from .forms import ApprovalForm, ClaimForm
from .models import RollClaim, RosterApproval
from .state import RosterState, current_claim, lock_section, revision_for, section_write, teacher_sections, with_guardian_proof


def data(request):
    return request.POST if request.method == 'POST' else None


def check_revision(form, revision):
    if form.cleaned_data['revision'] == revision:
        return True
    form.add_error(None, 'This synthetic roster changed. Reopen the page to review the current version. Nothing was saved.')
    return False


@require_role('parent')
@require_http_methods(['GET', 'POST'])
@section_write
def claim(request, pk):
    school = request.membership.school
    children = with_guardian_proof(linked(request)).filter(
        pk=pk, guardian_proof__isnull=False, parent__is_active=True, parent__membership__active=True,
        parent__membership__role='parent', parent__membership__school=school,
    )
    if request.method == 'POST':
        lock_section(Section.objects.filter(school=school, pk__in=children.values('section_id')))
    child = get_object_or_404(children.select_related('roll_claim__guardian', 'parent__membership'))
    active = current_claim(child, child.section)
    previous = getattr(child, 'roll_claim', None)
    revision = revision_for(str(child.pk), child.section_id, child.roll, child.guardian_proof,
                            previous.revision if previous else 0)
    form = ClaimForm(data(request), initial={'revision': revision, 'roll': active.claimed_roll if active else None})
    status = 400 if form.is_bound else 200
    if form.is_valid():
        if not check_revision(form, revision):
            status = 409
        else:
            roll = form.cleaned_data['roll']
            if not active or active.claimed_roll != roll or active.corrected_roll is not None:
                RollClaim.objects.update_or_create(child=child, defaults={
                    'section_id': child.section_id, 'guardian_id': child.guardian_proof, 'claimed_roll': roll,
                    'corrected_roll': None, 'corrected_by': None, 'revision': previous.revision + 1 if previous else 1,
                })
            return redirect('roster:claim', pk=pk)
    return render(request, 'roster/claim.html', {'child': child, 'claim': active, 'form': form}, status=status)


def get_teacher_section(request, pk):
    sections = teacher_sections(request).filter(pk=pk)
    if request.method == 'POST':
        lock_section(sections)
    return get_object_or_404(sections)


@require_role('teacher')
@require_http_methods(['GET', 'POST'])
@section_write
def section_review(request, pk):
    section = get_teacher_section(request, pk)
    state = RosterState(section)
    form = ApprovalForm(data(request), initial={'revision': state.revision})
    status = 400 if form.is_bound else 200
    if form.is_valid():
        note = form.cleaned_data['note']
        if not check_revision(form, state.revision):
            status = 409
        elif state.current:
            form.add_error(None, 'This synthetic roster is already approved. Nothing was saved.')
            status = 409
        elif not state.rolls:
            form.add_error(None, 'At least one resolved roll is needed for a rehearsal roster.')
        elif (state.gaps or state.exceptions) and not note:
            form.add_error('note', 'Record how you are holding the listed gaps and exceptions.')
        else:
            RosterApproval.objects.create(section=section, approved_by=request.user, fingerprint=state.fingerprint,
                                          rolls=state.rolls, gaps=state.gaps, exceptions=state.exceptions, note=note)
            return redirect('roster:section', pk=pk)
    return render(request, 'roster/section.html', {'section': section, 'state': state, 'form': form}, status=status)


@require_role('teacher')
@require_http_methods(['GET', 'POST'])
@section_write
def correct(request, pk, child_pk):
    section = get_teacher_section(request, pk)
    state = RosterState(section)
    row = next((row for row in state.rows if row.child.pk == child_pk and row.claim), None)
    if row is None:
        raise Http404
    claim = row.claim
    revision = revision_for(state.revision, str(child_pk))
    form = ClaimForm(data(request), initial={'revision': revision, 'roll': claim.effective_roll})
    form.fields['roll'].label = 'Corrected roll'
    status = 400 if form.is_bound else 200
    if form.is_valid():
        if not check_revision(form, revision):
            status = 409
        else:
            roll = form.cleaned_data['roll']
            if roll != claim.effective_roll:
                claim.corrected_roll = roll
                claim.corrected_by = request.user
                claim.revision += 1
                claim.save(update_fields=['corrected_roll', 'corrected_by', 'revision'])
            return redirect('roster:section', pk=pk)
    return render(request, 'roster/claim.html', {'child': row.child, 'claim': claim, 'form': form, 'teacher': True}, status=status)
