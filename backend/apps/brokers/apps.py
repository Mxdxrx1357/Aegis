from django.apps import AppConfig


class BrokersConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.brokers"
    verbose_name = "Broker connections"

    def ready(self):
        from . import signals  # noqa: F401 - connects the receiver.
