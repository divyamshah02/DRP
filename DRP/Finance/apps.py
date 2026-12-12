from django.apps import AppConfig


class FinanceConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'Finance'

    def ready(self):
        from . import permissions, postings  # noqa: F401  (register permissions and the other modules' event handlers)
