from datetime import timedelta
from uuid import uuid4
from django.test import TestCase, Client
from django.urls import reverse
from django.utils import timezone
from portal.models import School,Membership
from django.contrib.auth import get_user_model
from .pilot_readiness import PilotCheck,admission_blockers,record_admission
from orders.models import IDOrder
from schooldesk.models import Child,Section

class ReadinessTests(TestCase):
 def setUp(self):
  self.school=School.objects.create(name='pilot');self.user=get_user_model().objects.create(username='qa');Membership.objects.create(user=self.user,school=self.school,role='ops')
 def check(self,kind='school',**data):
  return PilotCheck.objects.create(kind=kind,school=self.school,actor=self.user,data=data,equipment='kit 1')
 def test_fresh_expiry_supersede_cross_tenant_and_empty_forms(self):
  self.assertIn('school rehearsal missing',admission_blockers(self.school,'kit 1'))
  c=self.check();self.assertNotIn('school rehearsal missing',admission_blockers(self.school,'kit 1'))
  self.assertTrue(any('another equipment' in x for x in admission_blockers(self.school,'kit 2')))
  PilotCheck.objects.create(kind='forms',school=self.school,actor=self.user,data={'attempt':0,'expected':0,'units':0,'duplicate':True},equipment='kit 1')
  self.assertTrue(any('every family' in x for x in admission_blockers(self.school,'kit 1')))
  from .pilot_readiness import PilotSupersession
  PilotSupersession.objects.create(pilot_check=c,actor=self.user,reason='new school contract')
  self.assertIn('school rehearsal missing',admission_blockers(self.school,'kit 1'))
  c.expires=timezone.now()-timedelta(seconds=1);c.save()
  self.assertEqual(PilotCheck.objects.filter(pk=c.pk).count(),1)
 def test_ops_ui_scope_and_no_release(self):
  other=School.objects.create(name='other'); section=Section.objects.create(school=self.school,name='A');child=Child.objects.create(section=section,roll=1,school_name='Synthetic');order=IDOrder.objects.create(school=self.school,child=child)
  self.client.force_login(self.user)
  url=reverse('operations:evidence',args=[self.school.pk]);r=self.client.get(url);self.assertEqual(r.status_code,200)
  r=self.client.post(url,{'kind':'forms','summary':'one family','equipment':'kit 1','attempt':0,'expected':0,'units':0,'school':other.pk,'child':child.pk,'proof':uuid4()})
  self.assertContains(r,'must cover at least one family')
  data={'attempt':1,'expected':1,'units':1,'duplicate':True,'kind':'forms','summary':'one family','equipment':'kit 1'}
  r=self.client.post(url,data);self.assertEqual(r.status_code,302);self.assertEqual(PilotCheck.objects.filter(school=self.school).count(),1)
  r=self.client.post(reverse('operations:invalidate',args=[self.school.pk,uuid4()]));self.assertEqual(r.status_code,404)
  self.client.logout();self.assertEqual(self.client.get(url).status_code,302)
 def test_admission_is_never_authorization(self):
  self.assertRaises(ValueError,record_admission,self.school,self.user,'')
  self.check()
  d=record_admission(self.school,self.user,'kit 1')
  self.assertFalse(d.valid);self.assertTrue(d.blockers)
