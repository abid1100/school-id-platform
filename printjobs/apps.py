from django.apps import AppConfig


class PrintJobsConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'printjobs'

    def ready(self):
        from . import signals  # noqa: F401
