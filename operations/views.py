from django.contrib import messages
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from portal.access import require_role
from .forms import CollectionForm, FinanceForm, ReviewForm, SupportForm
from .models import Assignment, Handoff, Review, SupportCase


# Each role has its own URL and server-side scope; no caller-supplied school or actor.
DESKS = {
    'photographer': ('Photographer', 'Record a capture outcome', 'Use an assigned synthetic shoot. A retake or marker mismatch records an exception; no photographs are uploaded.', 'Your capture history'),
    'studio': ('Studio operator / owner', 'Record a proof check', 'Log a QC hold or send a synthetic proof version for independent review. This never authorizes printing.', 'Your proof checks'),
    'collector': ('Field collection', 'Declare a demo envelope', 'Record a count of simulated units for a second person to check. No money is collected.', 'Your custody history'),
    'finance': ('Finance', 'Acknowledge custody', 'Enter your independent count. A mismatch is recorded as a discrepancy, not a payment or settlement.', 'School custody log'),
    'ops': ('Platform operations', 'Open a support case', 'Report a school-level issue. Categories only: no names, pupil records or attachments.', 'School support queue'),
}


def desk(request, lane, form, history):
    title, action, boundary, heading = DESKS[lane]
    return render(request, 'operations/desk.html', dict(title=title, action=action, boundary=boundary,
                  heading=heading, form=form, history=history.order_by('-pk')[:100], school=request.membership.school))


def saved(request):
    messages.success(request, 'Demo record saved.')
    return redirect(request.path)


def posted(request):
    return request.POST if request.method == 'POST' else None


def review_desk(request, lane):
    jobs = Assignment.objects.filter(school=request.membership.school, assignee=request.user, lane=lane).order_by('code')
    form = ReviewForm(posted(request), jobs=jobs, lane=lane)
    if form.is_valid():
        Review.objects.create(actor=request.user, **form.cleaned_data)
        return saved(request)
    return desk(request, lane, form, Review.objects.filter(assignment__in=jobs, actor=request.user).select_related('assignment'))


@require_role('photographer')
@require_http_methods(['GET', 'POST'])
def photographer(request):
    return review_desk(request, 'photographer')


@require_role('studio')
@require_http_methods(['GET', 'POST'])
def studio(request):
    return review_desk(request, 'studio')


@require_role('collector')
@require_http_methods(['GET', 'POST'])
def collector(request):
    history = Handoff.objects.filter(school=request.membership.school, sender=request.user)
    form = CollectionForm(posted(request))
    if form.is_valid():
        Handoff.objects.create(school=request.membership.school, sender=request.user, **form.cleaned_data)
        return saved(request)
    return desk(request, 'collector', form, history)


@require_role('finance')
@require_http_methods(['GET', 'POST'])
def finance(request):
    history = Handoff.objects.filter(school=request.membership.school)
    pending = history.filter(receiver__isnull=True).exclude(sender=request.user)
    form = FinanceForm(posted(request))
    form.fields['handoff'].queryset = pending.order_by('pk')
    if form.is_valid():
        # Compare-and-set prevents simultaneous acknowledgements from overwriting the first count.
        if pending.filter(pk=form.cleaned_data['handoff'].pk).update(receiver=request.user,
                counted=form.cleaned_data['counted'], acknowledged=timezone.now()):
            return saved(request)
        form.add_error('handoff', 'This envelope is no longer pending.')
    return desk(request, 'finance', form, history)


@require_role('ops')
@require_http_methods(['GET', 'POST'])
def ops(request):
    school = request.membership.school
    form = SupportForm(posted(request))
    if form.is_valid():
        SupportCase.objects.create(school=school, actor=request.user, **form.cleaned_data)
        return saved(request)
    return desk(request, 'ops', form, SupportCase.objects.filter(school=school))
