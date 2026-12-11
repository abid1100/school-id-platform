from operations.models import Assignment
from schooldesk.models import Section

from .models import ShootScope, ShootSession


def current_sections(school):
    # Section.teacher is set by the school desk's VP approval action; a pending
    # TeacherRequest grants nothing. Synthetic seed sections are preassigned there.
    return Section.objects.filter(school=school, teacher__is_active=True,
                                  teacher__membership__school=school, teacher__membership__role='teacher',
                                  teacher__membership__active=True)


def current_assignments(school, lane):
    return Assignment.objects.filter(school=school, lane=lane, assignee__is_active=True,
                                     assignee__membership__school=school, assignee__membership__role=lane,
                                     assignee__membership__active=True)


def scopes_for(request):
    school = request.membership.school
    scopes = ShootScope.objects.filter(section__in=current_sections(school),
                                      capture_assignment__in=current_assignments(school, 'photographer'),
                                      studio_assignment__in=current_assignments(school, 'studio'))
    if request.membership.role == 'teacher':
        scopes = scopes.filter(section__teacher=request.user)
    return scopes.select_related('section', 'capture_assignment', 'studio_assignment')


def sessions_for(request, lane):
    assignment = {'photographer': 'capture_assignment', 'studio': 'studio_assignment'}[lane]
    return ShootSession.objects.filter(scope__in=scopes_for(request).filter(**{f'{assignment}__assignee': request.user})).select_related(
        'scope__section', f'scope__{assignment}')
