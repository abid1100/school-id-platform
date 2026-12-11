from django.test import TestCase, RequestFactory
from django.contrib.auth.models import User
from django.http import HttpResponse
from django.core.exceptions import PermissionDenied

class AccessTests(TestCase):
    def test_current_membership_not_cached(self):
        from portal.access import require_role
        from portal.models import Membership, School
        user = User.objects.create_user('synthetic')
        member = Membership.objects.create(user=user, school=School.objects.create(name='Demo'), role='vp')
        req = RequestFactory().get('/')
        req.user = user
        route = require_role('vp')(lambda r: HttpResponse(r.membership.school.name))
        self.assertEqual(route(req).content, b'Demo')
        for role, active in [('teacher', True), ('vp', False)]:
            member.role, member.active = role, active
            member.save()
            with self.assertRaises(PermissionDenied): route(req)
