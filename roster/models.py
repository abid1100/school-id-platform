from django.conf import settings
from django.db import models
from django.db.models import Q


class RollClaim(models.Model):
    child = models.OneToOneField('schooldesk.Child', on_delete=models.PROTECT, related_name='roll_claim')
    section = models.ForeignKey('schooldesk.Section', on_delete=models.PROTECT)
    guardian = models.ForeignKey('schooldesk.GuardianLink', on_delete=models.PROTECT)
    claimed_roll = models.PositiveIntegerField()
    corrected_roll = models.PositiveIntegerField(null=True)
    corrected_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name='+')
    revision = models.PositiveBigIntegerField(default=1)

    @property
    def effective_roll(self):
        return self.corrected_roll if self.corrected_roll is not None else self.claimed_roll

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(claimed_roll__range=(1, 9999)), name='roster_valid_claim_roll'),
            models.CheckConstraint(
                condition=(Q(corrected_roll__isnull=True, corrected_by__isnull=True) |
                           Q(corrected_roll__isnull=False, corrected_roll__range=(1, 9999), corrected_by__isnull=False)),
                name='roster_valid_correction',
            ),
        ]


class RosterApproval(models.Model):
    section = models.ForeignKey('schooldesk.Section', on_delete=models.PROTECT, related_name='roster_approvals')
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    fingerprint = models.CharField(max_length=64)
    rolls = models.JSONField()
    gaps = models.JSONField()
    exceptions = models.JSONField()
    note = models.CharField(max_length=400, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
