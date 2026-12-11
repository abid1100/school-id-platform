from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import IntegrityError, connections, transaction
from django.test import Client, TestCase, TransactionTestCase
from django.urls import reverse

from operations.models import Assignment
from portal.models import Membership, School
from schooldesk.models import Child, FormRevision, GuardianLink, Section
from shoot.models import ShootScope, ShootSession

from .models import RollClaim, RosterApproval
from .state import lock_section


def route(name, *args):
    return reverse(f'roster:{name}', args=args)


class RosterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        north = School.objects.create(name='Synthetic North')
        south = School.objects.create(name='Synthetic South')
        cls.users = {}
        for key, role, school in (
            ('vp', 'vp', north), ('teacher', 'teacher', north), ('peer', 'teacher', north),
            ('other_teacher', 'teacher', south), ('one', 'parent', north), ('two', 'parent', north),
            ('three', 'parent', north), ('other_parent', 'parent', south), ('other_vp', 'vp', south),
            ('capture', 'photographer', north), ('studio', 'studio', north),
        ):
            user = get_user_model().objects.create_user(username=key)
            Membership.objects.create(user=user, school=school, role=role)
            cls.users[key] = user
        cls.section = Section.objects.create(school=north, teacher=cls.users['teacher'], name='9A')
        cls.peer = Section.objects.create(school=north, teacher=cls.users['peer'], name='9B')
        cls.other = Section.objects.create(school=south, teacher=cls.users['other_teacher'], name='9A')
        cls.one, cls.two, cls.three, cls.unverified, cls.other_child, cls.peer_child = [
            Child.objects.create(section=section, roll=roll, school_name=name, parent=cls.users[key])
            for section, roll, name, key in (
                (cls.section, 1, 'Synthetic <One>', 'one'), (cls.section, 2, 'Synthetic Two', 'two'),
                (cls.section, 3, 'Synthetic Three', 'three'), (cls.section, 4, 'Synthetic Unverified', 'one'),
                (cls.other, 1, 'Synthetic South Only', 'other_parent'), (cls.peer, 1, 'Synthetic Peer', 'one'),
            )
        ]
        for child, section, vp in (
            (cls.one, cls.section, 'vp'), (cls.two, cls.section, 'vp'), (cls.three, cls.section, 'vp'),
            (cls.other_child, cls.other, 'other_vp'), (cls.peer_child, cls.peer, 'vp'),
        ):
            GuardianLink.objects.create(child=child, parent=child.parent, school=section.school, verified_by=cls.users[vp])
        capture = Assignment.objects.create(school=north, assignee=cls.users['capture'], lane='photographer', code='synthetic-capture')
        studio = Assignment.objects.create(school=north, assignee=cls.users['studio'], lane='studio', code='synthetic-studio')
        cls.scope = ShootScope.objects.create(section=cls.section, capture_assignment=capture,
                                              studio_assignment=studio, configured_by=cls.users['vp'])

    def visit(self, actor, target, data=None):
        self.client.force_login(self.users[actor])
        return self.client.get(target) if data is None else self.client.post(target, data)

    def payload(self, actor, target, **fields):
        page = self.visit(actor, target)
        self.assertEqual(page.status_code, 200)
        return {'revision': page.context['form']['revision'].value(), **fields}

    def claim(self, actor, child, roll):
        target = route('claim', child.pk)
        self.assertRedirects(self.visit(actor, target, self.payload(actor, target, roll=roll)), target)

    def teacher_url(self):
        return route('section', self.section.pk)

    def claims_with_conflict(self):
        self.claim('one', self.one, 1)
        self.claim('two', self.two, 1)
        self.claim('three', self.three, 3)

    def approve_data(self, **fields):
        return self.payload('teacher', self.teacher_url(), confirm='on', **fields)

    def approve(self, **fields):
        target = self.teacher_url()
        self.assertRedirects(self.visit('teacher', target, self.approve_data(**fields)), target)

    def test_thin_flow_duplicate_claims_private_and_counts_separate(self):
        target = self.teacher_url()
        self.assertContains(self.visit('teacher', '/school/teacher/'), target)
        family = self.visit('one', '/school/parent/')
        self.assertContains(family, route('claim', self.one.pk))
        self.assertNotContains(family, route('claim', self.two.pk))
        self.assertNotContains(family, route('claim', self.unverified.pk))
        self.assertNotContains(family, 'Synthetic Two')
        for _ in range(2):
            FormRevision.objects.create(child=self.one, actor=self.users['one'], printed_name='Synthetic ID form')
        self.claims_with_conflict()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Child.objects.create(section=self.section, roll=1, school_name='Synthetic duplicate enrolment')
        page = self.visit('teacher', target)
        for text in ('Synthetic &lt;One&gt;', 'Roll claim forms received: 3', 'Distinct rolls claimed: 2',
                     'Pupils with an ID form: 1', 'Ready rolls: 3', 'Gaps (held or missing): 1, 2, 4', 'Duplicate claim for roll 1'):
            self.assertContains(page, text)
        first = self.visit('one', route('claim', self.one.pk))
        self.assertNotContains(first, 'Duplicate')
        self.assertNotContains(first, 'Synthetic Two')
        self.assertNotContains(first, 'Synthetic Peer')
        self.assertEqual(self.visit('teacher', target, self.approve_data()).status_code, 400)
        data = self.approve_data(note='Hold disputed <synthetic> rolls; missing form for roll 4.')
        self.assertRedirects(self.visit('teacher', target, data), target)
        page = self.visit('teacher', target)
        self.assertContains(page, 'Approved for synthetic rehearsal: 1 roll')
        self.assertContains(page, 'Hold disputed &lt;synthetic&gt; rolls')
        self.assertEqual(self.visit('teacher', target, data).status_code, 409)
        self.assertEqual(RosterApproval.objects.count(), 1)
        self.assertEqual(RosterApproval.objects.get().gaps, [1, 2, 4])

    def test_correction_is_separate_and_stales_approval_and_old_tabs(self):
        self.claims_with_conflict()
        self.approve(note='Only synthetic roll 3 is resolved.')
        parent_url = route('claim', self.two.pk)
        old_parent = self.payload('two', parent_url, roll=1)
        old_approval = self.approve_data(note='Old snapshot.')
        correct = route('correct', self.section.pk, self.two.pk)
        old_correction = self.payload('teacher', correct, roll=2)
        self.assertRedirects(self.visit('teacher', correct, old_correction), self.teacher_url())
        self.assertEqual(self.visit('teacher', correct, old_correction).status_code, 409)
        self.assertEqual(self.visit('two', parent_url, old_parent).status_code, 409)
        self.assertEqual(self.visit('teacher', self.teacher_url(), old_approval).status_code, 409)
        self.assertContains(self.visit('teacher', self.teacher_url()), 'Approval is stale')
        self.assertContains(self.visit('teacher', self.teacher_url()), 'Ready rolls: 1, 2, 3')
        self.assertContains(self.visit('two', parent_url), 'Teacher-corrected roll: 2')
        claim = RollClaim.objects.get(child=self.two)
        self.assertEqual((claim.claimed_roll, claim.corrected_roll, claim.corrected_by), (1, 2, self.users['teacher']))
        self.two.refresh_from_db()
        self.assertEqual((self.two.roll, self.two.form_version, self.two.revisions.count()), (2, 0, 0))
        self.approve(note='Hold synthetic roll 4, no claim.')
        self.claim('two', self.two, 1)
        self.assertContains(self.visit('teacher', self.teacher_url()), 'Approval is stale')
        self.assertContains(self.visit('teacher', self.teacher_url()), 'Duplicate claim for roll 1')

    def test_same_class_codes_role_scope_and_guardian_proof(self):
        target = self.teacher_url()
        for name in ('peer', 'other_teacher'):
            self.assertEqual(self.visit(name, target).status_code, 404)
            self.assertEqual(self.visit(name, target, {}).status_code, 404)
            self.assertEqual(self.visit(name, route('correct', self.section.pk, self.two.pk), {}).status_code, 404)
        self.assertEqual(self.visit('vp', target, {}).status_code, 403)
        self.assertEqual(self.visit('teacher', route('correct', self.section.pk, self.peer_child.pk), {}).status_code, 404)
        self.assertEqual(self.visit('teacher', route('correct', self.section.pk, self.other_child.pk), {}).status_code, 404)
        for child in (self.two, self.other_child, self.unverified):
            guessed = route('claim', child.pk)
            self.assertEqual(self.visit('one', guessed).status_code, 404)
            self.assertEqual(self.visit('one', guessed, {}).status_code, 404)
        self.claim('one', self.one, 1)
        self.claim('other_parent', self.other_child, 1)
        self.assertContains(self.visit('other_teacher', route('section', self.other.pk)), 'Roll claim forms received: 1')
        self.assertNotContains(self.visit('teacher', target), 'Synthetic South Only')
        self.assertNotContains(self.visit('teacher', target), 'Duplicate claim')
        self.users['one'].membership.active = False
        self.users['one'].membership.save(update_fields=['active'])
        self.assertEqual(self.visit('one', route('claim', self.one.pk)).status_code, 403)
        self.assertContains(self.visit('teacher', target), 'Roll claim forms received: 0')
        self.client.logout()
        self.assertEqual(self.client.get(target).status_code, 302)

    def test_claim_replay_bad_values_and_csrf(self):
        target = route('claim', self.one.pk)
        data = self.payload('one', target, roll=1)
        for roll in (0, 10000, 'x'):
            self.assertEqual(self.visit('one', target, {**data, 'roll': roll}).status_code, 400)
        other = route('claim', self.peer_child.pk)
        self.assertEqual(self.visit('one', other, data).status_code, 409)
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.users['one'])
        self.assertEqual(csrf.post(target, data).status_code, 403)
        csrf.get(target)
        self.assertEqual(csrf.post(target, data, HTTP_X_CSRFTOKEN=csrf.cookies['csrftoken'].value).status_code, 302)
        self.assertEqual(self.visit('one', target, {**data, 'roll': 3}).status_code, 409)
        self.assertEqual(list(RollClaim.objects.values_list('claimed_roll', 'revision')), [(1, 1)])

    def test_rehearsal_uses_approved_snapshot_and_rejects_old_equal_count(self):
        prepare = reverse('shoot:prepare', args=[self.scope.pk])
        shoot_data = {'roster_source': 'class', 'confirmed_count': 1, 'confirmed': 'on'}
        self.claim('three', self.three, 3)
        self.assertContains(self.visit('teacher', prepare), 'Roster awaiting approval')
        self.assertEqual(self.visit('teacher', prepare, shoot_data).status_code, 409)
        self.approve(note='Only roll 3 ready.')
        page = self.visit('teacher', prepare)
        self.assertContains(page, 'Approved for synthetic rehearsal: 1 roll')
        old = {**shoot_data, 'roster_revision': page.context['form']['roster_revision'].value()}
        self.claim('one', self.one, 1)
        self.claim('three', self.three, 2)
        self.assertContains(self.visit('teacher', prepare), 'Approval is stale')
        self.approve(note='Only roll 1 ready, same count as before.')
        self.assertEqual(self.visit('teacher', prepare, old).status_code, 409)
        page = self.visit('teacher', prepare)
        fresh = {**shoot_data, 'roster_revision': page.context['form']['roster_revision'].value()}
        self.assertRedirects(self.visit('teacher', prepare, fresh), prepare)
        self.assertEqual(ShootSession.objects.get().roster, [1])
        self.claim('one', self.one, 2)
        self.assertContains(self.visit('teacher', prepare), 'Approval is stale')
        self.assertEqual(ShootSession.objects.get().roster, [1])
        self.assertEqual(self.visit('teacher', prepare, fresh).status_code, 409)
        self.assertEqual(ShootSession.objects.count(), 1)

    def test_new_enrolment_stales_approval_without_editing_it(self):
        self.claim('one', self.one, 1)
        self.approve(note='Missing claims for 2, 3, and 4.')
        old = self.approve_data(note='Snapshot before new enrollment.')
        add = reverse('schooldesk:add_roll', args=[self.section.pk])
        self.assertEqual(self.visit('teacher', add, {'roll': 5, 'school_name': 'Synthetic new pupil'}).status_code, 302)
        self.assertEqual(self.visit('teacher', self.teacher_url(), old).status_code, 409)
        self.assertContains(self.visit('teacher', self.teacher_url()), 'Approval is stale')
        self.assertContains(self.visit('teacher', self.teacher_url()), 'Gaps (held or missing): 2, 3, 4, 5')


class RosterRaceTest(TransactionTestCase):
    def test_two_simultaneous_approvals_commit_only_once(self):
        school = School.objects.create(name='Synthetic race school')
        teacher, parent, vp = [get_user_model().objects.create_user(username=role) for role in ('teacher', 'parent', 'vp')]
        for user, role in ((teacher, 'teacher'), (parent, 'parent'), (vp, 'vp')):
            Membership.objects.create(user=user, school=school, role=role)
        section = Section.objects.create(school=school, teacher=teacher, name='Synthetic 9A')
        child = Child.objects.create(section=section, parent=parent, roll=1, school_name='Synthetic pupil')
        guardian = GuardianLink.objects.create(child=child, parent=parent, school=school, verified_by=vp)
        RollClaim.objects.create(child=child, section=section, guardian=guardian, claimed_roll=1)

        target = route('section', section.pk)
        browsers = [Client(), Client()]
        for browser in browsers:
            browser.force_login(teacher)
        revision = browsers[0].get(target).context['form']['revision'].value()
        both_ready = Barrier(2, timeout=5)

        def contested_lock(sections):
            both_ready.wait()
            return lock_section(sections)

        def approve(browser):
            try:
                return browser.post(target, {'revision': revision, 'confirm': 'on'}).status_code
            finally:
                connections.close_all()

        with patch('roster.views.lock_section', side_effect=contested_lock), ThreadPoolExecutor(max_workers=2) as threads:
            self.assertCountEqual(list(threads.map(approve, browsers)), [302, 409])
        self.assertEqual(RosterApproval.objects.get().rolls, [1])
