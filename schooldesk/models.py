import uuid

from django.conf import settings
from django.db import models


class Section(models.Model):
    school = models.ForeignKey('portal.School', on_delete=models.CASCADE)
    name = models.CharField(max_length=60)
    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='desk_sections')

    class Meta:
        ordering = ('name',)
        constraints = [models.UniqueConstraint(fields=('school', 'name'), name='desk_section_name')]

    def __str__(self):
        return self.name


class TeacherRequest(models.Model):
    section = models.ForeignKey(Section, on_delete=models.CASCADE)
    teacher = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='desk_requests')
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name='desk_approvals')
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('section', 'teacher'), name='desk_one_request')]


class Child(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    section = models.ForeignKey(Section, on_delete=models.CASCADE, related_name='children')
    form_version = models.PositiveBigIntegerField(default=0, editable=False)
    roll = models.PositiveIntegerField()
    school_name = models.CharField(max_length=100, verbose_name='Name on school record')
    parent = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name='desk_children')

    class Meta:
        ordering = ('section__name', 'roll')
        constraints = [models.UniqueConstraint(fields=('section', 'roll'), name='desk_section_roll')]


class GuardianLink(models.Model):
    """Records the VP's private verification without storing identity documents."""
    child = models.ForeignKey(Child, on_delete=models.PROTECT, related_name='guardian_links')
    school = models.ForeignKey('portal.School', on_delete=models.PROTECT)
    parent = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    verified_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    verified_at = models.DateTimeField(auto_now_add=True)


class FormRevision(models.Model):
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name='revisions')
    printed_name = models.CharField(max_length=100)
    guardian_name = models.CharField(max_length=100, blank=True)
    address = models.CharField(max_length=300, blank=True)
    id_consent = models.BooleanField(default=False)
    notice_version = models.CharField(max_length=40, default='synthetic-id-v1')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    submitted_at = models.DateTimeField(auto_now_add=True)
