from django.test import TestCase, Client
from django.contrib.auth import get_user_model
from portal.access import LANDINGS
from portal.models import Membership, School

class RolePageMatrix(TestCase):
    @classmethod
    def setUpTestData(cls):
        school=School.objects.create(name='Matrix Fixture')
        for role in LANDINGS:
            user=get_user_model().objects.create_user(username=role)
            Membership.objects.create(user=user,school=school,role=role)

    def test_every_page_limits_access_and_is_not_cached(self):
        for role in LANDINGS:
            client=Client(); client.force_login(get_user_model().objects.get(username=role))
            for target,path in LANDINGS.items():
                with self.subTest(role=role,target=target):
                    response=client.get(path)
                    self.assertEqual(response.status_code,200 if role==target else 403)
                    if role==target:
                        self.assertIn('no-store',response.headers['Cache-Control'])
                        self.assertContains(response,'<form')

    def test_anonymous_requests_go_to_login(self):
        for path in LANDINGS.values():
            with self.subTest(path=path):
                response=self.client.get(path)
                self.assertEqual(response.status_code,302)
                self.assertTrue(response.url.startswith('/login/'))
