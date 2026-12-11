import uuid

from django.conf import settings
from django.db import models


class IDOrder(models.Model):
    child = models.OneToOneField('schooldesk.Child', on_delete=models.PROTECT, related_name='id_order')
    school = models.ForeignKey('portal.School', on_delete=models.PROTECT)
    opened_at = models.DateTimeField(auto_now_add=True)
    price_inr = models.PositiveSmallIntegerField(default=45, editable=False)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(price_inr=45), name='orders_fixed_demo_quote')]


class CashReceipt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.OneToOneField(IDOrder, on_delete=models.PROTECT, related_name='receipt')
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    issued_at = models.DateTimeField(auto_now_add=True)


class HostedTrial(models.Model):
    """Isolated test-mode observation; never a cash receipt or release permission."""
    order = models.OneToOneField(IDOrder, on_delete=models.PROTECT)
    school = models.ForeignKey('portal.School', on_delete=models.PROTECT)
    reference = models.CharField(max_length=40, unique=True)
    amount_paise = models.PositiveIntegerField()
    provider_id = models.CharField(max_length=80, unique=True, null=True)
    state = models.CharField(max_length=24, default='unconfirmed')
    checked_at = models.DateTimeField(auto_now=True)

