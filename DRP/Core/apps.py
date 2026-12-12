from django.apps import AppConfig


class CoreConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'Core'

    def ready(self):
        from . import approvals, audit, notifications, targets  # noqa: F401  (connect the platform features to every module)
