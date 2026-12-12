from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _sync_catalog(sender, **kwargs):
    from .services import sync_modules
    sync_modules()


class OrganizationConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'Organization'

    def ready(self):
        from . import catalog  # noqa: F401  (registers the module catalog)
        post_migrate.connect(_sync_catalog, sender=self)
