"""Run the dedicated sandbox runner HTTP service.

This is the only Compose service that mounts the Docker socket. It accepts
small, validated run requests from workers, enforces quotas and writes audit
events. See ``apps.strategies.runner_service`` for the API.
"""

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.strategies.runner_service import serve
from apps.strategies.sandbox import DockerSandboxRunner


class Command(BaseCommand):
    help = "Run the dedicated sandbox runner service."

    def handle(self, *args, **options):
        if not settings.SANDBOX_RUNNER_TOKEN:
            raise CommandError("SANDBOX_RUNNER_TOKEN must be set to start the runner service.")
        self.stdout.write(
            f"Starting sandbox runner on {settings.SANDBOX_RUNNER_BIND}:"
            f"{settings.SANDBOX_RUNNER_PORT}."
        )
        serve(
            token=settings.SANDBOX_RUNNER_TOKEN,
            host=settings.SANDBOX_RUNNER_BIND,
            port=settings.SANDBOX_RUNNER_PORT,
            runner_factory=DockerSandboxRunner,
            max_request_bytes=settings.SANDBOX_RUNNER_MAX_REQUEST_BYTES,
        )
