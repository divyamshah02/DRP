from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _sync_permissions(sender, **kwargs):
    from .services import sync_permissions
    sync_permissions()


class AccessControlConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'AccessControl'

    def ready(self):
        from . import core_permissions  # noqa: F401  (registers the core permission codes)
        post_migrate.connect(_sync_permissions, sender=self)
