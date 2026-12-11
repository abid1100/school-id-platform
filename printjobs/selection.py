from django.conf import settings
from django.db import models
class PortraitSelection(models.Model):
    child=models.ForeignKey('schooldesk.Child',on_delete=models.PROTECT)
    manifest=models.ForeignKey('shoot.Manifest',on_delete=models.PROTECT)
    roll=models.PositiveIntegerField()
    frame=models.CharField(max_length=64)
    photo_sha256=models.CharField(max_length=64)
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['manifest','child'],name='one_candidate_per_manifest_child')]
