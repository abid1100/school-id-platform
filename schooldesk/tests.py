from django.contrib.auth import get_user_model
from django.test import TestCase
from portal.models import Membership, School
from .models import Section, TeacherRequest, Child, FormRevision
from .demo import seed


class Desks(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = School.objects.create(name='Synthetic North')
        cls.other = School.objects.create(name='Synthetic South')
        cls.users = {}
        for key, role, school in [('vp','vp',cls.school), ('teacher','teacher',cls.school), ('parent','parent',cls.school), ('peer','teacher',cls.school), ('family','parent',cls.school), ('remote','vp',cls.other)]:
            user = get_user_model().objects.create_user(username=key)
            Membership.objects.create(school=school, user=user, role=role, active=True)
            cls.users[key] = user
        seed(cls.school, cls.users)

    def login(self, key):
        self.client.force_login(self.users[key])

    def test_request_approval_and_roll_boundary(self):
        self.login('vp')
        self.assertEqual(self.client.post('/school/vp/', {'name':'New section'}).status_code, 302)
        sec = Section.objects.get(name='New section', school=self.school)
        child = Child.objects.create(section=sec, roll=3, school_name='Synthetic Learner')
        self.login('peer')
        self.assertNotContains(self.client.get('/school/teacher/'), child.school_name)
        self.assertEqual(self.client.post('/school/teacher/', {'section':sec.pk, 'teacher':self.users['teacher'].pk, 'approved':True}).status_code, 302)
        req = TeacherRequest.objects.get(section=sec, teacher=self.users['peer'])
        url = f'/school/vp/requests/{req.pk}/approve/'
        self.assertEqual(self.client.post(url).status_code, 403)
        self.login('remote')
        self.assertEqual(self.client.post(url).status_code, 404)
        self.login('vp')
        self.assertEqual(self.client.get(url).status_code, 405)
        self.assertEqual(self.client.post(url).status_code, 302)
        self.login('peer')
        self.assertContains(self.client.get('/school/teacher/'), child.school_name)
        self.login('teacher')
        self.assertNotContains(self.client.get('/school/teacher/'), child.school_name)

    def test_parent_updates_only_linked_child_and_can_withdraw(self):
        child = Child.objects.get(parent=self.users['parent'])
        url = f'/school/parent/{child.pk}/'
        self.assertNotEqual(self.client.get(url).status_code, 200)
        self.login('family')
        self.assertNotContains(self.client.get('/school/parent/'), child.school_name)
        self.assertEqual(self.client.post(url, {'printed_name':'Not mine'}).status_code, 404)
        self.login('parent')
        self.assertEqual(self.client.get('/school/teacher/').status_code, 403)
        self.assertContains(self.client.get(url), child.school_name)
        for consent in [True, False]:
            payload = {'version':self.client.get(url).context['form']['version'].value(), 'printed_name':'Synthetic Card Name', 'roll':99, 'parent':self.users['family'].pk}
            if consent:
                payload['id_consent'] = 'on'
            self.assertEqual(self.client.post(url, payload).status_code, 302)
            rev = FormRevision.objects.filter(child=child).latest('pk')
            self.assertEqual((rev.printed_name,rev.id_consent,rev.actor_id), ('Synthetic Card Name',consent,self.users['parent'].pk))
        child.refresh_from_db()
        self.assertNotEqual(child.roll, 99)
        self.assertEqual(child.parent, self.users['parent'])
        self.assertEqual(child.revisions.count(), 2)

    def test_teacher_adds_roll_only_to_own_section(self):
        own = Section.objects.get(teacher=self.users['teacher'])
        foreign = Section.objects.create(school=self.other, name='Other school', teacher=self.users['teacher'])
        url = lambda s: f'/school/teacher/sections/{s.pk}/rolls/'
        data = {'roll':7, 'school_name':'Synthetic New', 'parent':self.users['parent'].pk}
        self.login('peer')
        self.assertEqual(self.client.post(url(own),data).status_code,404)
        self.login('teacher')
        self.assertEqual(self.client.post(url(foreign),data).status_code,404)
        self.assertEqual(self.client.post(url(own),data).status_code,302)
        child = Child.objects.get(section=own, roll=7)
        self.assertIsNone(child.parent_id)
        self.assertContains(self.client.post(url(own),{**data, 'school_name':'Replacement'}),'already occupied')
        child.refresh_from_db()
        self.assertEqual(child.school_name, 'Synthetic New')

    def test_vp_does_not_see_teacher_name_after_school_move(self):
        Membership.objects.filter(user=self.users['teacher']).update(school=self.other)
        self.login('vp')
        response = self.client.get('/school/vp/')
        self.assertNotContains(response, 'Demo 9A — teacher')
        self.assertContains(response, 'Assignment needs review')

    def test_stale_relationships_do_not_cross_school(self):
        foreign = Section.objects.create(school=self.other, name='Foreign Section', teacher=self.users['teacher'])
        hidden = Child.objects.create(section=foreign, school_name='Foreign Child', roll=1, parent=self.users['parent'])
        self.login('parent')
        landing = self.client.get('/school/parent/', follow=True)
        self.assertContains(landing, 'School ID form')
        self.assertNotContains(landing, hidden.school_name)
        self.assertEqual(self.client.get(f'/school/parent/{hidden.pk}/').status_code,404)
        self.login('teacher')
        self.assertNotContains(self.client.get('/school/teacher/'), hidden.school_name)
        self.client.post('/school/teacher/', {'section':foreign.pk})
        self.assertFalse(TeacherRequest.objects.filter(section=foreign).exists())
        req = TeacherRequest.objects.get(section__name='Demo 9B')
        Membership.objects.filter(user=req.teacher).update(active=False)
        self.login('vp')
        self.assertEqual(self.client.post(f'/school/vp/requests/{req.pk}/approve/').status_code,404)
        req.section.refresh_from_db()
        self.assertIsNone(req.section.teacher_id)

    def test_verified_link_is_private_audited_and_not_transferable(self):
        child = Child.objects.get(parent=None)
        url = f'/school/vp/children/{child.pk}/guardian/'
        account = self.users['parent']
        data = {'parent': account.pk, 'verified': 'on'}
        self.assertEqual(self.client.get(url).status_code, 302)
        self.login('teacher')
        self.assertEqual(self.client.post(url, data).status_code, 403)
        self.login('remote')
        self.assertEqual(self.client.post(url, data).status_code, 404)
        self.login('vp')
        self.assertContains(self.client.get('/school/vp/'), url)
        self.assertIn('verified', self.client.post(url, {'parent': account.pk}).context['form'].errors)
        for field, value in [('school', self.other), ('role', 'teacher'), ('active', False)]:
            Membership.objects.filter(user=account).update(**{field: value})
            self.assertIn('parent', self.client.post(url, data).context['form'].errors)
            Membership.objects.filter(user=account).update(school=self.school, role='parent', active=True)
        account.is_active = False
        account.save()
        self.assertIn('parent', self.client.post(url, data).context['form'].errors)
        account.is_active = True
        account.save()
        self.assertContains(self.client.post(url, data, follow=True), 'Guardian link saved')
        audit = child.guardian_links.get()
        self.assertEqual((audit.parent, audit.verified_by, audit.school), (account, self.users['vp'], self.school))
        self.assertIsNotNone(audit.verified_at)
        self.assertEqual(account.desk_children.count(), 2)
        self.assertContains(self.client.post(url, {**data, 'parent': self.users['family'].pk}), 'separate resolution')
        child.refresh_from_db()
        self.assertEqual(child.parent, account)
        self.assertEqual(child.guardian_links.count(), 1)

    def test_old_tab_cannot_restore_withdrawn_consent(self):
        self.login('parent')
        child = Child.objects.get(parent=self.users['parent'])
        url = f'/school/parent/{child.pk}/'
        get_version = lambda: self.client.get(url).context['form']['version'].value()
        grant = {'printed_name': 'Synthetic', 'id_consent': 'on', 'version': get_version()}
        self.assertContains(self.client.post(url, grant, follow=True), 'ID form saved')
        old_tab = {**grant, 'version': get_version()}
        self.assertEqual(self.client.post(url, {'printed_name': 'Synthetic', 'version': old_tab['version']}).status_code, 302)
        self.assertContains(self.client.post(url, old_tab), 'newer form', status_code=409)
        self.client.post(url, {'printed_name': 'Synthetic', 'id_consent': 'on'})
        self.assertFalse(child.revisions.latest('pk').id_consent)
        self.assertEqual(child.revisions.count(), 2)

    def test_seed_repeat_preserves_records(self):
        before = [m.objects.count() for m in (Section,TeacherRequest,Child)]
        seed(self.school,self.users)
        self.assertEqual(before,[m.objects.count() for m in (Section,TeacherRequest,Child)])
