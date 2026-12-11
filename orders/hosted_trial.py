"""Operator-driven staging workflow. No product route calls this module."""
from uuid import uuid4
from django.db import transaction
from .models import CashReceipt, HostedTrial, IDOrder


class TrialError(Exception):
    pass


def _order(school, order):
    obj = IDOrder.objects.select_for_update(of=('self',)).filter(pk=order, school_id=school, child__section__school_id=school).first()
    if obj is None or CashReceipt.objects.filter(order_id=order).exists():
        raise TrialError('Order is unavailable for a hosted test.')
    return obj


def _record(school, order, entity, expected_id=None):
    with transaction.atomic():
        obj = _order(school, order)
        t = HostedTrial.objects.select_for_update().get(order=obj, school_id=school)
        pid = entity.get('id')
        status = entity.get('status')
        paid = entity.get('amount_paid')
        if not (isinstance(pid,str) and pid.startswith('plink_') and len(pid)<=80 and
                (not expected_id or pid==expected_id) and (not t.provider_id or pid==t.provider_id) and
                entity.get('reference_id')==t.reference and entity.get('currency')=='INR' and
                type(entity.get('amount')) is int and entity['amount']==t.amount_paise==obj.price_inr*100 and
                type(paid) is int and status in ('created','paid','expired','cancelled') and
                paid==(t.amount_paise if status=='paid' else 0)):
            raise TrialError('Provider identity, amount, or status did not match; manual review required.')
        if t.state=='test_paid' and status!='paid':
            raise TrialError('Inconsistent observation after paid; manual review required.')
        t.provider_id = pid
        t.state = 'test_'+status
        t.save(update_fields=('provider_id','state','checked_at'))
        return t


def start(school, order, create):
    with transaction.atomic():
        obj = _order(school, order)
        t, new = HostedTrial.objects.get_or_create(order=obj,defaults={'school_id':school,'amount_paise':obj.price_inr*100,'reference':'qa'+uuid4().hex})
        if t.school_id!=school or t.amount_paise!=obj.price_inr*100:
            raise TrialError('Stored test binding does not match order.')
        if not new:
            if t.provider_id:
                return t
            raise TrialError('An attempt already exists. Look up the reference in the test dashboard; do not create another link.')
    # Commit the stable reference before outbound I/O; never auto-retry an unclear POST.
    try:
        result = create(t.reference,t.amount_paise)
    except Exception:
        raise TrialError('Unconfirmed creation. Recover the existing reference from the provider test dashboard.') from None
    return _record(school,order,result)


def reconcile(school, order, fetch, candidate=None):
    with transaction.atomic():
        obj = _order(school,order)
        t = HostedTrial.objects.filter(order=obj,school_id=school).first()
        if not t or (candidate and t.provider_id and candidate!=t.provider_id) or not (candidate or t.provider_id):
            raise TrialError('No matching test link to fetch.')
        pid = t.provider_id or candidate
    try:
        result = fetch(pid)
    except Exception:
        raise TrialError('Provider read failed. Existing local state is unchanged.') from None
    return _record(school,order,result,pid)
