from django.db import transaction
from portal.models import Membership
from .models import Child, Section, TeacherRequest


@transaction.atomic
def seed(school, users):
    """Create synthetic fixtures only; never reset submitted forms or approvals."""
    for role in ('vp', 'teacher', 'parent'):
        if not Membership.objects.filter(school=school, active=True, user=users[role], role=role).exists():
            raise ValueError(f'Missing active {role} for this school')
    section, _ = Section.objects.get_or_create(school=school, name='Demo 9A', defaults={'teacher':users['teacher']})
    pending, _ = Section.objects.get_or_create(school=school, name='Demo 9B')
    TeacherRequest.objects.get_or_create(section=pending, teacher=users['teacher'])
    Child.objects.get_or_create(section=section, roll=1, defaults={'school_name':'Demo Student A', 'parent':users['parent']})
    Child.objects.get_or_create(section=section, roll=2, defaults={'school_name':'Demo Student B'})
