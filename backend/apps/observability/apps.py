from django.apps import AppConfig


class ObservabilityConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.observability"
    verbose_name = "Observability"

    def ready(self):
        try:
            import apps.observability.signals  # noqa: F401
        except Exception:  # noqa: BLE001
            pass
        try:
            from apps.observability import tracing

            tracing.configure_tracing()
        except Exception:  # noqa: BLE001
            pass
