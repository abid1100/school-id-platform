"""Offline wire-contract tests. No account, provider calls, database or order lab."""
import base64
import io
import json
import os
import ssl
from unittest import TestCase
from unittest.mock import patch

from orders import razorpay_test as adapter


ENTITY = {
    'id': 'plink_ExjpAUN3gVHrPJ', 'reference_id': 'TS1989', 'currency': 'INR',
    'amount': 4500, 'amount_paid': 0, 'status': 'created',
    'short_url': 'https://rzp.io/i/nxrHnLJ',
}
ENV = {'IDCARD_RZP_TEST_KEY_ID': 'rzp_test_EXAMPLEONLY123',
       'IDCARD_RZP_TEST_KEY_SECRET': 'offline-only',
       'HTTPS_PROXY': 'http://proxy.invalid:3128'}


class PaymentLinkContract(TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, ENV))
        self.enterContext(patch('socket.getaddrinfo', side_effect=AssertionError('network forbidden')))
        self.factory = self.enterContext(patch.object(adapter, 'HTTPSConnection', autospec=True))
        self.conn = self.factory.return_value
        self.response = self.conn.getresponse.return_value
        self.response.status = 200
        self.response.getheader.return_value = None
        self.reply(dict(ENTITY, customer={'email': 'private@example.invalid'}, notes={'x': 'private'}))

    def reply(self, entity):
        self.response.read.side_effect = io.BytesIO(json.dumps(entity).encode()).read

    def test_create_standard_link_over_direct_verified_https(self):
        self.assertEqual(adapter.create_link('TS1989', 4500), ENTITY)
        (host,), options = self.factory.call_args
        self.assertEqual(host, 'api.razorpay.com')
        self.assertTrue(0 < options['timeout'] <= 15)
        self.assertTrue(options['context'].check_hostname)
        self.assertEqual(options['context'].verify_mode, ssl.CERT_REQUIRED)
        self.conn.set_tunnel.assert_not_called()
        (method, path), wire = self.conn.request.call_args
        self.assertEqual((method, path), ('POST', '/v1/payment_links'))
        self.assertEqual(wire['headers']['Content-Type'], 'application/json')
        auth = wire['headers']['Authorization']
        self.assertEqual(auth, 'Basic ' + base64.b64encode(b'rzp_test_EXAMPLEONLY123:offline-only').decode())
        self.assertEqual(json.loads(wire['body']), {
            'reference_id': 'TS1989', 'amount': 4500, 'currency': 'INR',
            'accept_partial': False, 'reminder_enable': False,
            'notify': {'sms': False, 'email': False},
        })
        self.conn.close.assert_called_once()

    def test_fetch_validates_id_and_returns_documented_states(self):
        for state, paid in [('created', 0), ('partially_paid', 2000), ('cancelled', 0),
                            ('expired', 0), ('paid', 4500)]:
            with self.subTest(state=state):
                data = dict(ENTITY, status=state, amount_paid=paid, short_url='https://rzp.io/rzp/D6W1Xk3u')
                self.reply(data)
                self.assertEqual(adapter.fetch_link(ENTITY['id']), data)
                (method, path), wire = self.conn.request.call_args
                self.assertEqual((method, path), ('GET', '/v1/payment_links/' + ENTITY['id']))
                self.assertIsNone(wire['body'])
        self.reply(dict(ENTITY, id='plink_KBnb7I424Rc1R9'))
        with self.assertRaises(adapter.RazorpayTestError):
            adapter.fetch_link(ENTITY['id'])

    def test_only_configured_test_key_can_issue_either_request(self):
        for key, secret in [('', ''), ('rzp_live_EXAMPLEONLY123', 'secret'), ('rzp_test_', 'x'),
                            ('rzp_test_key:bad', 'x'), ('rzp_test_key', ''), ('rzp_test_key', '\t')]:
            with self.subTest(key=key), patch.dict(os.environ, {
                'IDCARD_RZP_TEST_KEY_ID': key, 'IDCARD_RZP_TEST_KEY_SECRET': secret,
            }):
                for call, args in [(adapter.fetch_link, (ENTITY['id'],)),
                                   (adapter.create_link, ('TS1989', 4500))]:
                    with self.assertRaises(adapter.RazorpayTestError):
                        call(*args)
        self.factory.assert_not_called()

    def test_invalid_input_never_connects(self):
        for ref, amount in [('a@b.co', 4500), ('a'*41, 4500), ('', 4500), (None, 4500),
                            ('r', True), ('r', 4500.0), ('r', 99), ('r', -1), ('r', 10**100)]:
            with self.subTest(ref=ref, amount=amount), self.assertRaises(adapter.RazorpayTestError):
                adapter.create_link(ref, amount)
        for link in ['https://other.invalid', '../other', 'plink_id?x', 'plink_', 'plink_a/b', None]:
            with self.subTest(link=link), self.assertRaises(adapter.RazorpayTestError):
                adapter.fetch_link(link)
        self.factory.assert_not_called()

    def test_create_rejects_mismatched_or_nonfresh_entities(self):
        for change in [dict(reference_id='other'), dict(amount=4510), dict(currency='USD'),
                       dict(status='paid', amount_paid=4500), dict(amount_paid=400)]:
            self.reply(dict(ENTITY, **change))
            with self.subTest(change=change), self.assertRaises(adapter.RazorpayTestError):
                adapter.create_link('TS1989', 4500)

    def test_invalid_provider_entities_fail_closed(self):
        changes = [dict(id='order_wrong'), dict(reference_id=None), dict(currency='EUR'),
                   dict(amount='4500'), dict(amount=4500.0), dict(amount_paid=False),
                   dict(status=[]), dict(status='captured'), dict(status='paid', amount_paid=45),
                   dict(amount_paid=-1), dict(status='partially_paid', amount_paid=4501)]
        for bad in [None, [], {}, *[{k: v for k, v in ENTITY.items() if k != key} for key in ENTITY],
                    *[dict(ENTITY, **c) for c in changes]]:
            self.reply(bad)
            with self.subTest(bad=bad), self.assertRaises(adapter.RazorpayTestError):
                adapter.fetch_link(ENTITY['id'])

    def test_hosted_url_is_literal_https_allowlist_not_a_suffix_match(self):
        for url in ['http://rzp.io/i/a', 'https://rzp.io.attacker.invalid/i/a',
                    'https://user@rzp.io/i/a', 'https://rzp.io:443/i/a', '//rzp.io/i/a',
                    'https://rzp.io/i/../x', 'https://rzp.io/i/%2e%2e', 'https://rzp.io/i/',
                    'https://rzp.io/i/a?next=b', 'https://rzp.io/i/a#', 'https://rzp.io/i/a\n',
                    'https://rzp.io/other/a', 'https://rzp.io\\@other.invalid/i/a', None]:
            self.reply(dict(ENTITY, short_url=url))
            with self.subTest(url=url), self.assertRaises(adapter.RazorpayTestError):
                adapter.create_link('TS1989', 4500)

    def test_redirects_and_http_failures_do_not_read_or_retry(self):
        for status in [301, 302, 303, 307, 308, 401, 429, 503]:
            with self.subTest(status=status):
                self.factory.reset_mock()
                self.response.status = status
                with self.assertRaises(adapter.RazorpayTestError) as ex:
                    adapter.create_link('TS1989', 4500)
                self.assertIn(str(status), str(ex.exception))
                self.response.read.assert_not_called()
                self.factory.assert_called_once()
                self.conn.request.assert_called_once()
                self.response.close.assert_called_once()
                self.conn.close.assert_called_once()

    def test_post_timeout_is_ambiguous_redacted_and_never_retried(self):
        self.conn.getresponse.side_effect = TimeoutError('opaque private detail: offline-only')
        with self.assertRaises(adapter.RazorpayTestError) as ex:
            adapter.create_link('TS1989', 4500)
        self.assertNotIn('offline-only', str(ex.exception))
        self.assertIsNone(ex.exception.__context__)
        self.factory.assert_called_once()
        self.conn.request.assert_called_once()
        self.conn.close.assert_called_once()

    def test_malformed_duplicate_and_oversized_bodies_are_rejected(self):
        normal = json.dumps(ENTITY).encode()
        for body in [b'\xff', b'bad secret text', b'['*1500 + b']'*1500,
                     b'{"currency":"USD",' + normal[1:], normal + b' '*65536]:
            self.response.read.side_effect = io.BytesIO(body).read
            with self.subTest(size=len(body)), self.assertRaises(adapter.RazorpayTestError) as ex:
                adapter.fetch_link(ENTITY['id'])
            self.assertNotIn('secret', str(ex.exception))
            self.assertEqual(self.response.read.call_args.args, (65537,))

    def test_bad_declared_lengths_not_accepted(self):
        for length in ['-1', 'not-a-length', '65537', '900']:
            self.response.getheader.side_effect = lambda k: length if k.lower() == 'content-length' else None
            self.reply(ENTITY)
            with self.subTest(length=length), self.assertRaises(adapter.RazorpayTestError):
                adapter.fetch_link(ENTITY['id'])

    def test_ambient_debug_does_not_enable_wire_or_tls_key_logging(self):
        with patch.dict(os.environ, {'SSLKEYLOGFILE': 'NUL'}):
            adapter.create_link('TS1989', 4500)
        self.conn.set_debuglevel.assert_called_once_with(0)
        self.assertIsNone(self.factory.call_args.kwargs['context'].keylog_filename)
