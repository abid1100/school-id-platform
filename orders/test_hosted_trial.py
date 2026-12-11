"""Offline tests of the staging-only order binding, not provider transactions."""
from unittest.mock import Mock
from django.contrib.auth import get_user_model
from django.test import TestCase
from portal.models import School
from schooldesk.models import Section, Child
from orders.models import IDOrder, CashReceipt


class TrialTests(TestCase):
    def setUp(self):
        self.school = School.objects.create(name='Test school')
        section = Section.objects.create(school=self.school, name='A')
        self.child = Child.objects.create(section=section, roll=1, school_name='Synthetic')
        self.order = IDOrder.objects.create(school=self.school, child=self.child)
        self.other = School.objects.create(name='Other')
        self.receipt_owner = get_user_model().objects.create(username='qa')

    def entity(self, ref, amount, status='created'):
        return dict(id='plink_Trial001', reference_id=ref, amount=amount, amount_paid=amount if status=='paid' else 0, currency='INR', status=status, short_url='https://rzp.io/i/Trial001')

    def test_repeated_create_then_fetch_is_one_test_binding_not_cash(self):
        from orders.hosted_trial import start, reconcile
        make = Mock(side_effect=self.entity)
        t = start(self.school.pk, self.order.pk, make)
        again = start(self.school.pk, self.order.pk, make)
        self.assertEqual(t.pk, again.pk)
        make.assert_called_once_with(t.reference, 4500)
        checked = reconcile(self.school.pk, self.order.pk, lambda _: self.entity(t.reference,4500,'paid'))
        self.assertEqual(checked.state, 'test_paid')
        self.assertFalse(CashReceipt.objects.exists())

    def test_ambiguous_create_is_not_retried_and_verified_id_can_recover(self):
        from orders.hosted_trial import start, reconcile, TrialError
        from orders.models import HostedTrial
        make = Mock(side_effect=TimeoutError)
        with self.assertRaises(TrialError): start(self.school.pk,self.order.pk,make)
        with self.assertRaises(TrialError): start(self.school.pk,self.order.pk,make)
        self.assertEqual(make.call_count, 1)
        t = HostedTrial.objects.get(order=self.order)
        with self.assertRaises(TrialError): reconcile(self.school.pk,self.order.pk,lambda _: self.entity('wrong',4500), 'plink_Trial001')
        recovered = reconcile(self.school.pk,self.order.pk,lambda _: self.entity(t.reference,4500),'plink_Trial001')
        self.assertEqual(recovered.provider_id,'plink_Trial001')

    def test_other_school_cash_and_mismatched_paid_amount_refused(self):
        from orders.hosted_trial import start, reconcile, TrialError
        make = Mock(side_effect=self.entity)
        with self.assertRaises(TrialError): start(self.other.pk,self.order.pk,make)
        make.assert_not_called()
        t = start(self.school.pk,self.order.pk,make)
        with self.assertRaises(TrialError): reconcile(self.school.pk,self.order.pk,lambda _: dict(self.entity(t.reference,4500,'paid'),amount_paid=45))
        t.refresh_from_db(); self.assertNotEqual(t.state,'test_paid')
        CashReceipt.objects.create(order=self.order, issued_by=self.receipt_owner)
        with self.assertRaises(TrialError): start(self.school.pk,self.order.pk,make)
        with self.assertRaises(TrialError): reconcile(self.school.pk,self.order.pk,lambda _: self.entity(t.reference,4500,'paid'))
