from django.apps import AppConfig


class ProcurementConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'Procurement'

    def ready(self):
        from . import permissions  # noqa: F401  (registers the procurement permission codes)
