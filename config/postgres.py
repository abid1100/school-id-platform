"""Explicit local PostgreSQL settings; default settings still use SQLite."""
import os

from django.core.exceptions import ImproperlyConfigured

from .settings import *  # noqa: F403


def _required(key):
    value = os.environ.get(key)
    if not value:
        raise ImproperlyConfigured(f'{key} must be set for config.postgres')
    return value


DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'HOST': _required('PGHOST'),
        'PORT': _required('PGPORT'),
        'NAME': _required('PGDATABASE'),
        'USER': _required('PGUSER'),
        'PASSWORD': _required('PGPASSWORD'),
    }
}
