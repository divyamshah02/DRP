from django.apps import AppConfig


class HRConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'HR'

    def ready(self):
        from . import permissions  # noqa: F401  (registers the HR permission codes)
