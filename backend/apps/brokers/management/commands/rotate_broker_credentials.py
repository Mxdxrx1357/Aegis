"""Re-encrypt stored broker credentials with the active encryption key.

Usage::

    python manage.py rotate_broker_credentials

Set ``AEGIS_BROKER_ENCRYPTION_KEYS`` to a comma-separated list with the new key
first and old keys after it, then run this command. The new key encrypts all
stored credentials and old keys can be removed after the command succeeds.
"""

from django.core.management.base import BaseCommand

from apps.brokers.crypto import decrypt_credentials, rotate_token
from apps.brokers.models import BrokerConnection


class Command(BaseCommand):
    help = "Re-encrypt broker credentials with the active encryption key."

    def handle(self, *args, **options):
        updated = 0
        failed = 0
        for connection in BrokerConnection.objects.exclude(encrypted_credentials=""):
            token = connection.encrypted_credentials
            rotated, changed = rotate_token(token)
            if not decrypt_credentials(rotated):
                failed += 1
                self.stderr.write(f"Could not decrypt credentials for {connection.name}.")
                continue
            if changed:
                connection.encrypted_credentials = rotated
                connection.save(update_fields=["encrypted_credentials", "updated_at"])
                updated += 1
        self.stdout.write(
            self.style.SUCCESS(
                f"Rotated {updated} connection credential(s). {failed} failed."
            )
        )
