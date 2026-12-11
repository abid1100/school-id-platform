from django.contrib.auth import get_user_model
from django.test import TestCase

from portal.models import School, Membership
from .demo import seed
from .models import Assignment, Review, Handoff, SupportCase


class WorkPortals(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.school = School.objects.create(name='Demo North')
        cls.other = School.objects.create(name='Demo South')
        cls.users = {}
        for role in ('photographer', 'collector', 'studio', 'finance', 'ops'):
            user = get_user_model().objects.create_user('demo-' + role)
            Membership.objects.create(user=user, school=cls.school, role=role, active=True)
            cls.users[role] = user
        seed(cls.school, cls.users)

    def visit(self, role, data=None):
        self.client.force_login(self.users[role])
        url = '/work/' + role + '/'
        return self.client.get(url) if data is None else self.client.post(url, data)

    def test_assigned_capture_and_proof_only(self):
        for role, result in [('photographer', 'retake'), ('studio', 'hold')]:
            job = Assignment.objects.get(school=self.school, assignee=self.users[role])
            foreign = Assignment.objects.create(school=self.other, assignee=self.users[role], lane=role, code='DEMO-FOREIGN-' + role)
            peer = Assignment.objects.create(school=self.school, assignee=self.users['ops'], lane=role, code='DEMO-PEER-' + role)
            for forbidden in (foreign, peer):
                self.assertNotContains(self.visit(role), forbidden.code)
                self.visit(role, {'assignment': forbidden.pk, 'result': result})
                self.assertFalse(Review.objects.filter(assignment=forbidden).exists())
            self.assertEqual(self.visit(role, {'assignment': job.pk, 'result': result}).status_code, 302)
            self.assertEqual(job.reviews.latest('pk').result, result)
            self.assertContains(self.visit(role), job.reviews.latest('pk').get_result_display())

    def test_finance_reconciles_once(self):
        self.assertEqual(self.visit('collector', {'units': 43}).status_code, 302)
        item = Handoff.objects.latest('pk')
        self.assertEqual(item.sender, self.users['collector'])
        self.assertContains(self.visit('finance'), str(item))
        self.assertEqual(self.visit('finance', {'handoff': item.pk, 'counted': 40}).status_code, 302)
        self.visit('finance', {'handoff': item.pk, 'counted': 43})
        item.refresh_from_db()
        self.assertEqual((item.counted, item.receiver), (40, self.users['finance']))
        self.assertContains(self.visit('collector'), 'Discrepancy')

    def test_finance_rejects_foreign_and_self(self):
        for school, sender in [(self.other, self.users['collector']), (self.school, self.users['finance'])]:
            item = Handoff.objects.create(school=school, sender=sender, units=90)
            self.visit('finance', {'handoff': item.pk, 'counted': 90})
            item.refresh_from_db()
            self.assertIsNone(item.receiver)

    def test_ops_only_school_level_categories(self):
        self.assertEqual(self.visit('ops', {'category': 'device', 'priority': 'urgent', 'school': self.other.pk, 'pupil': 'IGNORE'}).status_code, 302)
        case = SupportCase.objects.latest('pk')
        self.assertEqual(case.school, self.school)
        self.assertContains(self.visit('ops'), case.get_category_display())
        self.assertNotContains(self.visit('ops'), 'IGNORE')

    def test_invalid_count_and_role_denied(self):
        count = Handoff.objects.count()
        self.visit('collector', {'units': 0})
        self.assertEqual(Handoff.objects.count(), count)
        self.assertNotEqual(self.client.get('/work/finance/').status_code, 200)

    def test_role_gates_and_inactive_membership(self):
        for role in self.users:
            self.client.force_login(self.users[role])
            for route in self.users:
                expected = 200 if role == route else 403
                self.assertEqual(self.client.get(f'/work/{route}/').status_code, expected)
        Membership.objects.filter(user=self.users['ops']).update(active=False)
        self.assertEqual(self.client.post('/work/ops/', {'category': 'device', 'priority': 'normal'}).status_code, 403)

    def test_matched_count_and_collector_history_isolation(self):
        other = get_user_model().objects.create_user('another-collector')
        env = Handoff.objects.create(school=self.school, sender=other, units=12)
        self.assertNotContains(self.visit('collector'), str(env))
        self.assertEqual(self.visit('finance', {'handoff': env.pk, 'counted': 12}).status_code, 302)
        env.refresh_from_db()
        self.assertEqual(env.status, 'Matched')
        self.assertIsNotNone(env.acknowledged)

    def test_no_print_release_choice(self):
        job = Assignment.objects.get(school=self.school, lane='studio')
        before = Review.objects.count()
        for result in ('release', 'retake'):
            response = self.visit('studio', {'assignment': job.pk, 'result': result})
            self.assertTrue(response.context['form'].has_error('result'))
        self.assertEqual(Review.objects.count(), before)

    def test_demo_seed_repeatable(self):
        counts = [model.objects.count() for model in (Assignment, Review, Handoff, SupportCase)]
        seed(self.school, self.users)
        self.assertEqual(counts, [model.objects.count() for model in (Assignment, Review, Handoff, SupportCase)])
