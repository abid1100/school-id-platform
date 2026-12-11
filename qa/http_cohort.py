"""Loopback-only HTTP rehearsal against an already-running synthetic Django site."""
import re
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from http.cookiejar import CookieJar
from ipaddress import IPv4Address
from time import perf_counter
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, HTTPErrorProcessor, ProxyHandler, Request, build_opener

from django.urls import reverse


class _UnexpectedResponse(ValueError):
    pass


def _origin(base_url):
    match = re.fullmatch(r'http://([0-9.]+):([0-9]{1,5})/?', base_url)
    if match:
        host, port = match.groups()
        if IPv4Address(host).is_loopback and 0 < int(port) <= 65535:
            return f'http://{host}:{int(port)}'
    raise ValueError('Expected an HTTP loopback IPv4 origin with an explicit port')


class _RawStatus(HTTPErrorProcessor):
    # Inspect every status ourselves: urllib must never follow a Location.
    def http_response(self, request, response):
        return response


class _Form(HTMLParser):
    """Extract inputs from the page's own POST form, not the header's logout form."""
    def __init__(self, path):
        super().__init__()
        self.path = path
        self.active = False
        self.inputs = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'form':
            self.active = ((attrs.get('method') or '').lower() == 'post' and
                           attrs.get('action', '') in ('', self.path))
        elif self.active and tag == 'input' and attrs.get('name'):
            self.inputs[attrs['name']] = attrs

    def handle_endtag(self, tag):
        if tag == 'form':
            self.active = False

    def hidden(self, name):
        field = self.inputs.get(name, {})
        if field.get('type') != 'hidden' or not field.get('value'):
            raise _UnexpectedResponse
        return field['value']


class _Session:
    def __init__(self, origin):
        self.origin = origin
        self.client = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()), _RawStatus())

    def form(self, path, required):
        with self.client.open(self.origin + path, timeout=15) as response:
            if response.status != 200 or response.headers.get_content_type() != 'text/html':
                raise _UnexpectedResponse
            body = response.read(1024 * 1024 + 1)
            if len(body) > 1024 * 1024:
                raise _UnexpectedResponse
        form = _Form(path)
        form.feed(body.decode('utf-8'))
        form.close()
        if not required.issubset(form.inputs):
            raise _UnexpectedResponse
        return form

    def post(self, path, fields, expected):
        request = Request(self.origin + path, data=urlencode(fields).encode('ascii'),
                          headers={'Content-Type': 'application/x-www-form-urlencoded'})
        with self.client.open(request, timeout=15) as response:
            if (response.status != 302 or
                    response.headers.get('Location') not in (expected, self.origin + expected)):
                raise _UnexpectedResponse


def _family(origin, fixture):
    user, password, child_uuid, printed_name = fixture
    result = {'user': user, 'ok': False, 'error': None, 'form_ms': None}
    stage = 'routes'
    try:
        login = reverse('login')
        child = reverse('schooldesk:child', args=[child_uuid])
        order = reverse('orders:open', args=[child_uuid])
        history = reverse('orders:parent')
        home = reverse('home')
        session = _Session(origin)
        stage = 'login_get'
        token = session.form(login, {'username', 'password'}).hidden('csrfmiddlewaretoken')
        stage = 'login_post'
        session.post(login, {'username': user, 'password': password, 'csrfmiddlewaretoken': token}, home)
        stage = 'form_get'
        form = session.form(child, {'printed_name', 'id_consent'})
        # Django rotates the CSRF secret on login. Use the authenticated form's token.
        token = form.hidden('csrfmiddlewaretoken')
        fields = {'csrfmiddlewaretoken': token, 'version': form.hidden('version'),
                  'printed_name': printed_name, 'id_consent': 'on'}
        stage = 'form_post'
        started = perf_counter()
        session.post(child, fields, child)
        result['form_ms'] = (perf_counter() - started) * 1000
        for stage in ('order_open', 'order_replay'):
            session.post(order, {'csrfmiddlewaretoken': token}, history)
        result['ok'] = True
    except Exception:
        # Network and parser exceptions may contain URLs, names, or response text.
        result['error'] = stage
    return result


def run_wave(base_url, fixtures, workers=8):
    """Return one result per input, in order. form_ms times an acknowledged save POST.

    Caller supplies configured Django routes and (username, password, child UUID,
    print name) tuples from a disposable database. Each family gets its own cookies.
    Invalid destinations are rejected even for empty waves.
    """
    origin = _origin(base_url)
    if not isinstance(workers, int) or workers < 1:
        raise ValueError('workers must be a positive integer')
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(lambda fixture: _family(origin, fixture), fixtures))
