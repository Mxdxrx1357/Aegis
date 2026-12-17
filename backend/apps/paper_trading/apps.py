from django.apps import AppConfig


class PaperTradingConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.paper_trading"
    label = "paper_trading"

    def ready(self):
        from . import signals  # noqa: F401 - connects the receiver.
