from django.contrib import messages
from django.db import transaction
from django.db.models import Exists, F, OuterRef
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe
from portal.access import require_role
from portal.models import Membership
from roster.state import with_guardian_proof
from .forms import GuardianForm, ParentForm, RollForm, SectionForm, TeacherForm
from .models import Child, GuardianLink, FormRevision, Section, TeacherRequest


def eligible_teachers(school):
    return Membership.objects.filter(school=school, role='teacher', active=True, user__is_active=True)


def pending(school):
    active_teachers = eligible_teachers(school).values('user_id')
    return TeacherRequest.objects.filter(section__school=school, section__teacher__isnull=True, approved_at__isnull=True, teacher_id__in=active_teachers)


@never_cache
@require_role('vp')
@require_http_methods(['GET', 'POST'])
def vp(request):
    school = request.membership.school
    sections = Section.objects.filter(school=school).select_related('teacher').prefetch_related('children').annotate(
        teacher_is_current=Exists(eligible_teachers(school).filter(user_id=OuterRef('teacher_id')))
    )
    form = SectionForm(request.POST if request.method == 'POST' else None)
    if form.is_valid():
        _, created = Section.objects.get_or_create(school=school, name=form.cleaned_data['name'])
        if created:
            return redirect('schooldesk:vp')
        form.add_error('name', 'This section already exists.')
    return render(request, 'schooldesk/vp.html', {'sections':sections, 'requests':pending(school).select_related('teacher', 'section'), 'form':form})


@never_cache
@require_role('vp')
@require_http_methods(['GET', 'POST'])
def guardian(request, pk):
    school = request.membership.school
    children = Child.objects.filter(section__school=school)
    child = get_object_or_404(children.select_related('section'), pk=pk)
    form = GuardianForm(request.POST if request.method == 'POST' else None, school=school)
    if form.is_valid():
        account = form.cleaned_data['parent']
        # The first write claims only an unlinked child; the audit commits with it.
        with transaction.atomic():
            changed = children.filter(pk=pk, parent=None, section__school__membership__user=account,
                                      section__school__membership__role='parent', section__school__membership__active=True,
                                      section__school__membership__user__is_active=True).update(parent=account)
            if changed:
                GuardianLink.objects.create(child=child, school=school, parent=account, verified_by=request.user)
                messages.success(request, f'Guardian link saved for {child.school_name} to {account.get_username()}.')
                return redirect('schooldesk:vp')
        child = get_object_or_404(children, pk=pk)
        if child.parent_id == account.pk:
            form.add_error('parent', 'This child is already linked to this account. No change was made.')
        elif child.parent_id:
            form.add_error('parent', 'This child already has a guardian. Request separate resolution; no link was changed.')
        else:
            form.add_error('parent', 'Choose an active parent account at this school.')
    return render(request, 'schooldesk/guardian.html', {'child': child, 'form': form})


@never_cache
@require_role('vp')
@require_POST
@transaction.atomic
def approve(request, pk):
    school = request.membership.school
    item = get_object_or_404(pending(school).exclude(teacher=request.user), pk=pk)
    updated = Section.objects.filter(pk=item.section_id, school=school, teacher__isnull=True).update(teacher_id=item.teacher_id)
    if not updated:
        return HttpResponse('This section already has a teacher.', status=409)
    item.approved_by = request.user
    item.approved_at = timezone.now()
    item.save(update_fields=['approved_by', 'approved_at'])
    return redirect('schooldesk:vp')


@never_cache
@require_role('teacher')
@require_http_methods(['GET', 'POST'])
def teacher(request):
    school = request.membership.school
    form = TeacherForm(request.POST if request.method == 'POST' else None, school=school)
    if form.is_valid():
        TeacherRequest.objects.get_or_create(section=form.cleaned_data['section'], teacher=request.user)
        return redirect('schooldesk:teacher')
    sections = Section.objects.filter(school=school, teacher=request.user).prefetch_related('children')
    return render(request, 'schooldesk/teacher.html', {'sections':sections, 'requests':pending(school).filter(teacher=request.user).select_related('section'), 'form':form})


@never_cache
@require_role('teacher')
@require_http_methods(['GET', 'POST'])
@transaction.atomic
def add_roll(request, pk):
    sections = Section.objects.filter(school=request.membership.school, teacher=request.user)
    section = get_object_or_404(sections.select_for_update(), pk=pk)
    form = RollForm(request.POST if request.method == 'POST' else None)
    if form.is_valid():
        _, created = Child.objects.get_or_create(section=section, roll=form.cleaned_data['roll'], defaults={'school_name':form.cleaned_data['school_name']})
        if created:
            return redirect('schooldesk:teacher')
        form.add_error('roll', 'This roll is already occupied. No record was changed.')
    return render(request, 'schooldesk/roll.html', {'section':section, 'form':form})


def linked(request):
    return Child.objects.filter(section__school=request.membership.school, parent=request.user).select_related('section')


@never_cache
@require_role('parent')
@require_safe
def parent(request):
    children = with_guardian_proof(linked(request))
    first_two = list(children[:2])
    if len(first_two) == 1:
        return redirect('schooldesk:child', pk=first_two[0].pk)
    return render(request, 'schooldesk/parent.html', {'children': children})


@never_cache
@require_role('parent')
@require_http_methods(['GET', 'POST'])
def child_form(request, pk):
    children = linked(request)
    child = get_object_or_404(children, pk=pk)
    previous = child.revisions.order_by('-pk').first()
    initial = {'version': child.form_version, 'printed_name':previous.printed_name if previous else child.school_name, 'id_consent':previous.id_consent if previous else False}
    initial.update(guardian_name=previous.guardian_name if previous else '', address=previous.address if previous else '')
    form = ParentForm(request.POST if request.method == 'POST' else None, initial=initial)
    if form.is_valid():
        version = form.cleaned_data['version']
        with transaction.atomic():
            if children.filter(pk=pk, form_version=version).update(form_version=F('form_version') + 1):
                FormRevision.objects.create(child=child, actor=request.user, printed_name=form.cleaned_data['printed_name'],
                                            guardian_name=form.cleaned_data.get('guardian_name',''), address=form.cleaned_data.get('address',''), id_consent=form.cleaned_data['id_consent'])
                messages.success(request, 'ID form saved.')
                return redirect('schooldesk:child', pk=pk)
        get_object_or_404(children, pk=pk)
        form.add_error('id_consent', 'A newer form was saved. Nothing changed. Reopen the current form to review ID permission.')
        return render(request, 'schooldesk/child.html', {'child': child, 'form': form, 'conflict': True}, status=409)
    return render(request, 'schooldesk/child.html', {'child':child, 'form':form, 'previous':previous, 'siblings':children.exclude(pk=pk).exists(), 'can_claim':with_guardian_proof(children).filter(pk=pk, guardian_proof=True).exists()})
