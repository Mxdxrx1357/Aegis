import os
import threading

from django.apps import AppConfig


class MarketsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.markets"
    verbose_name = "Markets"

    def ready(self):
        if os.environ.get("AEGIS_ALPACA_STREAM_ENABLED", "").strip().lower() not in {
            "1",
            "true",
            "yes",
            "on",
        }:
            return
        api_key = os.environ.get("AEGIS_ALPACA_STREAM_API_KEY", "").strip()
        api_secret = os.environ.get("AEGIS_ALPACA_STREAM_API_SECRET", "").strip()
        if not api_key or not api_secret:
            return

        def runner():
            try:
                import time

                time.sleep(2)
                from django.conf import settings

                from apps.markets.models import Instrument
                from apps.markets.realtime_alpaca import start_alpaca_price_stream_thread

                symbols = list(
                    Instrument.objects.filter(is_active=True)
                    .values_list("symbol", flat=True)
                    .distinct()
                )
                if not symbols:
                    return
                start_alpaca_price_stream_thread(
                    api_key=api_key,
                    api_secret=api_secret,
                    symbols=symbols,
                )
            except Exception:  # noqa: BLE001
                pass

        threading.Thread(target=runner, daemon=True, name="alpaca-stream-startup").start()
