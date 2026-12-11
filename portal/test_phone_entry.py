from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model
from unittest.mock import patch
from .models import Membership, School

class Entry(TestCase):
    def test_phone_instead_of_password(self):
        resp=self.client.get('/login/')
        self.assertContains(resp,'name="phone"'); self.assertNotContains(resp,'name="password"')

    def test_private_verified_phone_roundtrip(self):
        from .models import PhoneLogin
        user=get_user_model().objects.create_user('internal-key'); Membership.objects.create(user=user,school=School.objects.create(name='Example'),role='parent'); PhoneLogin.objects.create(user=user,phone='+919000000001')
        with patch('portal.phone.deliver') as delivery:
            self.client.post('/login/',{'phone':'9000000001'}); code=delivery.call_args.args[1]
        self.client.post('/login/code/',{'code':'wrong'}); self.assertNotIn('_auth_user_id',self.client.session)
        self.client.post('/login/code/',{'code':code}); self.assertEqual(str(user.pk),self.client.session['_auth_user_id']); self.client.logout()
        self.client.post('/login/code/',{'code':code}); self.assertNotIn('_auth_user_id',self.client.session)
