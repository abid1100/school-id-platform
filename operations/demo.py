from django.db import transaction
from .models import Assignment, Handoff, SupportCase


@transaction.atomic
def seed(school, users):
    for lane, code in [('photographer', 'DEMO-SHOOT-01'), ('studio', 'DEMO-PROOF-V1')]:
        Assignment.objects.get_or_create(school=school, code=code, defaults={'assignee': users[lane], 'lane': lane})
    if not Handoff.objects.filter(school=school, sender=users['collector']).exists():
        Handoff.objects.create(school=school, sender=users['collector'], units=25)
    if not SupportCase.objects.filter(school=school, actor=users['ops']).exists():
        SupportCase.objects.create(school=school, actor=users['ops'], category='schedule', priority='normal')
