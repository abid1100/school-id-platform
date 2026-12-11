"""Run with: python -B manage.py test qa.test_http_cohort (isolated test DB)."""
import secrets
import socket
from collections import Counter
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.signals import request_started
from django.test import LiveServerTestCase, SimpleTestCase, override_settings
from django.urls import reverse

from orders.models import IDOrder
from portal.models import Membership, School
from schooldesk.models import Child, FormRevision, Section


class DestinationTests(SimpleTestCase):
    def test_only_explicit_loopback_ipv4_http_origins(self):
        from qa.http_cohort import run_wave
        for url in ('http://localhost:8000', 'http://127.0.0.1', 'https://127.0.0.1:8000',
                    'http://192.0.2.1:8000', 'http://[::1]:8000', 'http://127.1:8000',
                    'http://user@127.0.0.1:8000', 'http://127.0.0.1:8000/login/',
                    'http://127.0.0.1:8000?query', 'http://127.0.0.1:0'):
            with self.subTest(url=url), self.assertRaises(ValueError):
                run_wave(url, [])
        self.assertEqual(run_wave('http://127.0.0.2:4567/', []), [])


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class FamilyHTTPTests(LiveServerTestCase):
    host = '127.0.0.1'

    def setUp(self):
        from qa.http_cohort import run_wave
        self.wave = run_wave
        password = secrets.token_urlsafe()
        self.user = get_user_model().objects.create_user('synthetic-family', password=password)
        school = School.objects.create(name='Synthetic school')
        Membership.objects.create(user=self.user, school=school, role='parent')
        section = Section.objects.create(school=school, name='A')
        self.child = Child.objects.create(section=section, school_name='Synthetic pupil',
                                          roll=1, parent=self.user, form_version=7)
        self.fixture = (self.user.username, password, self.child.pk, 'Test & child')

    def test_save_and_two_order_acknowledgements_through_real_http(self):
        calls = Counter()

        def count_request(sender, environ, **kwargs):
            calls[environ['REQUEST_METHOD'], environ['PATH_INFO']] += 1

        request_started.connect(count_request)
        self.addCleanup(request_started.disconnect, count_request)
        with patch.dict('os.environ', {'HTTP_PROXY': 'http://127.0.0.1:1', 'NO_PROXY': ''}):
            row, = self.wave(self.live_server_url, [self.fixture])
        self.assertTrue(row['ok'], row['error'])
        self.assertIsNone(row['error'])
        self.assertEqual(row['user'], self.user.username)
        self.assertIsInstance(row['form_ms'], float)
        self.assertGreater(row['form_ms'], 0)
        self.assertEqual(calls['POST', reverse('orders:open', args=[self.child.pk])], 2)
        self.child.refresh_from_db()
        self.assertEqual(self.child.form_version, 8)
        revision = FormRevision.objects.get(child=self.child)
        self.assertEqual(revision.printed_name, self.fixture[-1])
        self.assertEqual(revision.actor, self.user)
        self.assertTrue(revision.id_consent)
        self.assertEqual(IDOrder.objects.filter(child=self.child).count(), 1)

    def test_login_200_is_not_a_success(self):
        row, = self.wave(self.live_server_url, [(self.user.username, '', *self.fixture[2:])])
        self.assertEqual(row, {'user': self.user.username, 'ok': False,
                               'error': 'login_post', 'form_ms': None})

    @override_settings(LOGIN_REDIRECT_URL='http://127.0.0.1:1/not-the-app/')
    def test_wrong_redirect_is_not_accepted(self):
        attempted = []
        connect = socket.socket.connect
        allowed = ('127.0.0.1', self.server_thread.port)

        def record_connect(sock, address):
            attempted.append(address)
            if address != allowed:
                raise AssertionError('Unexpected connection attempt')
            return connect(sock, address)

        with patch.object(socket.socket, 'connect', record_connect):
            row, = self.wave(self.live_server_url, [self.fixture])
        self.assertEqual(set(attempted), {allowed})
        self.assertEqual(row['error'], 'login_post')
        self.assertIsNone(row['form_ms'])
        self.assertFalse(FormRevision.objects.exists())

    def test_form_validation_200_is_not_a_save(self):
        row, = self.wave(self.live_server_url, [(*self.fixture[:3], '')])
        self.assertEqual(row['error'], 'form_post')
        self.assertIsNone(row['form_ms'])
        self.assertFalse(IDOrder.objects.exists())

    def test_failed_family_does_not_abort_another_worker(self):
        invalid = ('unknown-family', secrets.token_urlsafe(), *self.fixture[2:])
        bad, good = self.wave(self.live_server_url, [invalid, self.fixture], workers=2)
        self.assertEqual((bad['user'], bad['error']), ('unknown-family', 'login_post'))
        self.assertEqual((good['user'], good['ok']), (self.user.username, True))
