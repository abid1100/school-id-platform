"""India Standard Payment Links, for server-side TEST credentials only."""
import base64
from contextlib import closing
from http.client import HTTPException, HTTPSConnection
import json
import os
import re
import ssl


_PATH = '/v1/payment_links'
_MAX_BYTES = 64 * 1024
_FIELDS = ('id', 'reference_id', 'amount', 'amount_paid', 'currency', 'status', 'short_url')
_REFERENCE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,39}')
_LINK_ID = re.compile(r'plink_[A-Za-z0-9]{1,64}')
_SHORT_URL = re.compile(r'https://rzp\.io/(?:i|rzp)/[A-Za-z0-9_-]{1,128}')
_STATES = ('created', 'partially_paid', 'paid', 'cancelled', 'expired')


class RazorpayTestError(Exception):
    """Safe to display. A failed create may still have created a remote link."""


def _matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _amount(value):
    return type(value) is int and 100 <= value <= 2**63 - 1


def _entity(data):
    invalid = 'Invalid payment-link response.'
    if not isinstance(data, dict) or not all(field in data for field in _FIELDS):
        raise RazorpayTestError(invalid)
    amount, paid, state = data['amount'], data['amount_paid'], data['status']
    if not (
        _matches(_LINK_ID, data['id']) and _matches(_REFERENCE, data['reference_id'])
        and _matches(_SHORT_URL, data['short_url']) and data['currency'] == 'INR'
        and state in _STATES and _amount(amount) and type(paid) is int and 0 <= paid <= amount
        and (state != 'created' or paid == 0) and (state != 'paid' or paid == amount)
        and (state != 'partially_paid' or 0 < paid < amount)
    ):
        raise RazorpayTestError(invalid)
    return {field: data[field] for field in _FIELDS}


def _authorization():
    key = os.environ.get('IDCARD_RZP_TEST_KEY_ID', '')
    secret = os.environ.get('IDCARD_RZP_TEST_KEY_SECRET', '')
    if not re.fullmatch(r'rzp_test_[A-Za-z0-9]+', key) or not re.fullmatch(r'[!-~]+', secret):
        raise RazorpayTestError('Valid Razorpay TEST credentials are required.')
    return 'Basic ' + base64.b64encode(f'{key}:{secret}'.encode('ascii')).decode('ascii')


def _unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON field')
        result[key] = value
    return result


def _read_entity(response):
    if not 200 <= response.status < 300:
        # Never process a Location, error body or remote reason phrase.
        raise RazorpayTestError(f'Payment-link API returned HTTP {response.status}.')
    length = response.getheader('Content-Length')
    if length is not None and (not re.fullmatch(r'[0-9]{1,5}', length) or int(length) > _MAX_BYTES):
        raise RazorpayTestError('Invalid payment-link response size.')
    raw = response.read(_MAX_BYTES + 1)
    if len(raw) > _MAX_BYTES or (length is not None and len(raw) != int(length)):
        raise RazorpayTestError('Invalid payment-link response size.')
    return _entity(json.loads(raw.decode('utf-8'), object_pairs_hook=_unique_keys))


def _exchange(method, path, payload):
    authorization = _authorization()
    # Verified system roots, but no SSLKEYLOGFILE. http.client uses direct sockets;
    # it has no environment proxy, redirect, cookie jar or automatic replay layer.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    with closing(HTTPSConnection('api.razorpay.com', timeout=8, context=context)) as conn:
        conn.set_debuglevel(0)
        conn.request(method, path, body=None if payload is None else json.dumps(payload), headers={
            'Authorization': authorization, 'Content-Type': 'application/json',
            'Accept': 'application/json',
        })
        with closing(conn.getresponse()) as response:
            return _read_entity(response)


def _request(method, path, payload=None):
    try:
        return _exchange(method, path, payload)
    except RazorpayTestError as exc:
        message = str(exc)
    except (OSError, HTTPException, ValueError, RecursionError):
        message = 'Payment-link API unavailable or returned an invalid response.'
    # Outside the handler: no chained provider error, credential-bearing HTTP
    # stack frame or raw response attached to the exception given to the caller.
    raise RazorpayTestError(message)


def create_link(reference: str, amount_paise: int) -> dict:
    """Create once. Caller supplies a unique, opaque reference containing no PII."""
    if not _matches(_REFERENCE, reference) or not _amount(amount_paise):
        raise RazorpayTestError('Invalid payment-link reference or amount.')
    link = _request('POST', _PATH, {
        'reference_id': reference, 'amount': amount_paise, 'currency': 'INR',
        'accept_partial': False, 'notify': {'sms': False, 'email': False},
        'reminder_enable': False,
    })
    if (link['reference_id'], link['amount'], link['status']) != (reference, amount_paise, 'created'):
        raise RazorpayTestError('Created payment link did not match the request.')
    return link


def fetch_link(link_id: str) -> dict:
    """Read by provider ID; caller must match reference and amount to its own order."""
    if not _matches(_LINK_ID, link_id):
        raise RazorpayTestError('Invalid payment-link ID.')
    link = _request('GET', f'{_PATH}/{link_id}')
    if link['id'] != link_id:
        raise RazorpayTestError('Fetched payment link did not match the request.')
    return link
