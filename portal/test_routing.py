from django.test import TestCase
from django.contrib.auth import get_user_model
from portal.models import Membership,School
from portal.access import LANDINGS

class NavigationTests(TestCase):
    def test_anonymous_and_every_landing(self):
        self.assertEqual(self.client.get('/').status_code,302)
        school=School.objects.create(name='Synthetic Gate')
        for role,path in LANDINGS.items():
            with self.subTest(role=role):
                user=get_user_model().objects.create_user(role)
                member=Membership.objects.create(user=user,school=school,role=role)
                self.client.force_login(user)
                self.assertRedirects(self.client.get('/'),path,fetch_redirect_response=False)
                member.active=False; member.save()
                self.assertEqual(self.client.get('/').status_code,403)
                self.client.logout()
