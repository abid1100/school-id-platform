from django.conf import settings
from django.db import models
from django.db.models import Q


class ShootScope(models.Model):
    section = models.ForeignKey('schooldesk.Section', on_delete=models.PROTECT)
    capture_assignment = models.ForeignKey('operations.Assignment', on_delete=models.PROTECT, related_name='+')
    studio_assignment = models.ForeignKey('operations.Assignment', on_delete=models.PROTECT, related_name='+')
    configured_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')

    class Meta:
        constraints = [models.UniqueConstraint(fields=['section', 'capture_assignment', 'studio_assignment'],
                                               name='shoot_unique_scope')]


class ShootSession(models.Model):
    class RosterSource(models.TextChoices):
        CLASS = 'class', 'Teacher-confirmed demo class rolls'
        SYNTHETIC = 'synthetic', 'Explicit synthetic roll list'

    scope = models.ForeignKey(ShootScope, on_delete=models.PROTECT)
    prepared_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    roster_source = models.CharField(max_length=9, choices=RosterSource.choices)
    roster = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)
    started_ms = models.PositiveBigIntegerField(null=True)
    ended_ms = models.PositiveBigIntegerField(null=True)
    active_roll = models.PositiveIntegerField(null=True)
    revision = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['scope'], condition=Q(ended_ms__isnull=True), name='shoot_one_unfinished_scope'),
            models.CheckConstraint(condition=Q(ended_ms__isnull=True) | Q(started_ms__isnull=False), name='shoot_end_requires_start'),
            models.CheckConstraint(condition=Q(active_roll__isnull=True) | Q(started_ms__isnull=False, ended_ms__isnull=True),
                                   name='shoot_active_requires_open'),
        ]


class CaptureEvent(models.Model):
    class Action(models.TextChoices):
        START = 'start', 'Start session'
        IN_PROCESS = 'in_process', 'In process'
        DONE = 'done', 'Done'
        ABSENT = 'absent', 'Absent'
        RETAKE = 'retake', 'Retake'
        END = 'end', 'End session'

    session = models.ForeignKey(ShootSession, on_delete=models.PROTECT, related_name='events')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    action = models.CharField(max_length=10, choices=Action.choices)
    roll = models.PositiveIntegerField(null=True)
    time_ms = models.PositiveBigIntegerField()
    token = models.UUIDField()
    revision = models.PositiveIntegerField()

    class Meta:
        ordering = ('revision',)
        constraints = [
            models.UniqueConstraint(fields=['session', 'token'], name='shoot_unique_event_token'),
            models.UniqueConstraint(fields=['session', 'revision'], name='shoot_unique_event_revision'),
            models.CheckConstraint(condition=(Q(action__in=['start', 'end'], roll__isnull=True) |
                                               Q(action__in=['in_process', 'done', 'absent', 'retake'], roll__gt=0, roll__isnull=False)),
                                   name='shoot_event_roll_shape'),
        ]


class Manifest(models.Model):
    session = models.ForeignKey(ShootSession, on_delete=models.PROTECT, related_name='manifests')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    digest = models.CharField(max_length=64)
    frames = models.JSONField()
    result = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['session', 'digest'], name='shoot_unique_manifest')]
