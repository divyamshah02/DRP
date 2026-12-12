from django.apps import AppConfig


class InventoryConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'Inventory'

    def ready(self):
        from . import permissions  # noqa: F401  (registers the inventory permission codes)
