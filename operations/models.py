from django.conf import settings
from django.db import models
from django.db.models import Q, F
from uuid import uuid4
from django.utils import timezone


class Assignment(models.Model):
    school = models.ForeignKey('portal.School', on_delete=models.CASCADE)
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    lane = models.CharField(max_length=20, choices=[('photographer', 'Capture'), ('studio', 'Studio proof')])
    code = models.CharField(max_length=48)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['school', 'code'], name='ops_assignment_code')]

    def __str__(self):
        return self.code


class Review(models.Model):
    CAPTURE = [('logged', 'Synthetic capture logged'), ('retake', 'Retake needed'), ('marker', 'Marker mismatch — hold')]
    PROOF = [('hold', 'QC hold — layout overflow'), ('revision', 'Proof revision requested'), ('review', 'Ready for independent proof review')]
    assignment = models.ForeignKey(Assignment, on_delete=models.CASCADE, related_name='reviews')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    result = models.CharField(max_length=16, choices=CAPTURE + PROOF)
    created = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.assignment.code}: {self.get_result_display()}'


class Handoff(models.Model):
    school = models.ForeignKey('portal.School', on_delete=models.CASCADE)
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    receiver = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name='+')
    units = models.PositiveIntegerField()
    counted = models.PositiveIntegerField(null=True)
    created = models.DateTimeField(auto_now_add=True)
    acknowledged = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(units__gt=0), name='ops_nonempty_handoff'),
            models.CheckConstraint(condition=Q(receiver__isnull=True, counted__isnull=True, acknowledged__isnull=True) | (Q(receiver__isnull=False, counted__isnull=False, acknowledged__isnull=False) & ~Q(sender=F('receiver'))), name='ops_two_party_ack'),
        ]

    def __str__(self):
        return f'Envelope {self.pk} · {self.units} demo units'

    @property
    def status(self):
        if self.receiver_id is None:
            return 'Awaiting finance count'
        return 'Matched' if self.counted == self.units else 'Discrepancy — hold for review'


class SupportCase(models.Model):
    CATEGORIES = [('device', 'Station device issue'), ('access', 'Staff access issue'), ('schedule', 'Scheduling issue')]
    PRIORITIES = [('normal', 'Normal'), ('urgent', 'Urgent')]
    school = models.ForeignKey('portal.School', on_delete=models.CASCADE)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    category = models.CharField(max_length=16, choices=CATEGORIES)
    priority = models.CharField(max_length=10, choices=PRIORITIES)
    created = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'Support #{self.pk} · {self.get_category_display()} · {self.get_priority_display()}'


class PilotCheck(models.Model):
    kind = models.CharField(max_length=16,choices=[(x,x) for x in ('school','contract','photos','text','forms','queue','holds','handoffs','direction','fees','pdf','incidents','equipment')])
    proof = models.UUIDField(default=uuid4,unique=True,editable=False)
    school = models.ForeignKey('portal.School',on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    created = models.DateTimeField(default=timezone.now,editable=False)
    expires = models.DateTimeField(null=True)
    summary = models.CharField(max_length=140)
    equipment = models.CharField(max_length=180,blank=True)
    data = models.JSONField(default=dict)


class PilotAdmission(models.Model):
    school = models.ForeignKey('portal.School',on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    created = models.DateTimeField(default=timezone.now,editable=False)
    proof = models.UUIDField(default=uuid4,unique=True,editable=False)
    equipment = models.CharField(max_length=180)
    revision = models.CharField(max_length=64)
    valid = models.BooleanField()
    blockers = models.JSONField(default=list)


class PilotSupersession(models.Model):
    pilot_check = models.OneToOneField(PilotCheck,on_delete=models.PROTECT,related_name='invalidation')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    created = models.DateTimeField(default=timezone.now,editable=False)
    reason = models.CharField(max_length=180)
