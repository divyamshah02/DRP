from django.apps import AppConfig


class ProductionConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'Production'

    def ready(self):
        from . import permissions  # noqa: F401  (registers the production permission codes)
