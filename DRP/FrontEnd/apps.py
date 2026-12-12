from django.apps import AppConfig


class FrontEndConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'FrontEnd'

    def ready(self):
        from . import nav_core, nav_inventory, nav_procurement, nav_sales, nav_finance, nav_hr, nav_production, nav_platform  # noqa: F401  (register each module's sidebar items)
