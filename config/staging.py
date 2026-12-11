"""Explicit HTTPS staging profile. Never inherits a local key or SQLite fallback."""
import os,re
from django.core.exceptions import ImproperlyConfigured
if len(os.environ.get('DJANGO_SECRET_KEY',''))<50: raise ImproperlyConfigured('Set a unique DJANGO_SECRET_KEY of at least 50 characters.')
host=os.environ.get('SCHOOL_PUBLIC_HOST','')
if not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,63}',host):raise ImproperlyConfigured('Set SCHOOL_PUBLIC_HOST to the exact DNS hostname.')
from .postgres import *
DEBUG=False
ALLOWED_HOSTS=[host]
CSRF_TRUSTED_ORIGINS=['https://'+host]
SECURE_SSL_REDIRECT=True
SECURE_HSTS_SECONDS=3600
SESSION_COOKIE_SECURE=True
CSRF_COOKIE_SECURE=True
SECURE_REFERRER_POLICY='same-origin'
# Only enable behind an isolated ingress that strips/replaces the client header.
if os.environ.get('SCHOOL_TRUST_TLS_PROXY')=='1':SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO','https')
DATABASES['default']['OPTIONS']={'sslmode':'verify-full'}
STATIC_ROOT=BASE_DIR/'collected-static'
