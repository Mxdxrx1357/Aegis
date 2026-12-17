"""Docker sandbox runner for strategy versions.

The runner starts one short-lived container per run (ADR 0007) with no
network, a read-only root filesystem, a non-root user and resource limits.
One JSON document goes in on stdin and one JSON document comes out on stdout.
See ADR 0010 for the input and output checks.
"""

import json
import subprocess
from collections.abc import Sequence
from pathlib import Path

from .runner import (
    StrategyRunRequest,
    StrategyRunResult,
    StrategySandboxError,
    validate_output,
    validate_request,
)

DEFAULT_IMAGE = "aegis-strategy-sandbox:latest"
DEFAULT_TIMEOUT = 10.0
DEFAULT_MAX_OUTPUT_BYTES = 1_000_000
MAX_STDERR_CHARS = 500
# nobody:nogroup. The sandbox image must allow this user to read the code.
SANDBOX_USER = "65534:65534"
DEFAULT_SECCOMP_PROFILE = (
    Path(__file__).resolve().parents[3]
    / "infrastructure"
    / "docker"
    / "sandbox"
    / "seccomp.json"
)


class DockerSandboxRunner:
    """Run strategy code in a Docker container with no network access."""

    def __init__(
        self,
        *,
        image: str = DEFAULT_IMAGE,
        timeout: float = DEFAULT_TIMEOUT,
        max_output_bytes: int = DEFAULT_MAX_OUTPUT_BYTES,
        docker_command: Sequence[str] = ("docker",),
        seccomp_profile: str | Path | None = None,
    ):
        if timeout <= 0:
            raise ValueError("timeout must be greater than zero.")
        if max_output_bytes < 1:
            raise ValueError("max_output_bytes must be at least 1.")
        self.image = image
        self.timeout = timeout
        self.max_output_bytes = max_output_bytes
        self.docker_command = list(docker_command)
        profile = DEFAULT_SECCOMP_PROFILE if seccomp_profile is None else seccomp_profile
        self.seccomp_profile = Path(profile).resolve()
        if not self.seccomp_profile.is_file():
            raise ValueError(f"Seccomp profile not found: {self.seccomp_profile}")

    def build_command(self) -> list[str]:
        return [
            *self.docker_command,
            "run",
            "--rm",
            "--interactive",
            "--network",
            "none",
            "--read-only",
            "--tmpfs",
            "/tmp:rw,size=16m,noexec,nosuid",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--security-opt",
            f"seccomp={self.seccomp_profile}",
            "--user",
            SANDBOX_USER,
            "--memory",
            "256m",
            "--cpus",
            "1",
            "--pids-limit",
            "64",
            "--log-driver",
            "none",
            self.image,
        ]

    def run(self, request: StrategyRunRequest) -> StrategyRunResult:
        request = validate_request(request)
        payload = json.dumps(request.to_payload(), allow_nan=False).encode("utf-8")
        try:
            completed = subprocess.run(
                self.build_command(),
                input=payload,
                capture_output=True,
                timeout=self.timeout,
                check=False,
            )
        except FileNotFoundError as exc:
            raise StrategySandboxError(
                "Docker is not available. The sandbox cannot start."
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise StrategySandboxError(
                f"Strategy sandbox timed out after {self.timeout:g} seconds."
            ) from exc

        if completed.returncode != 0:
            message = f"Strategy sandbox exited with code {completed.returncode}."
            detail = self._stderr_excerpt(completed.stderr)
            if detail:
                message = f"{message} {detail}"
            raise StrategySandboxError(message)

        stdout = completed.stdout
        if len(stdout) > self.max_output_bytes:
            raise StrategySandboxError(
                f"Strategy output exceeded {self.max_output_bytes} bytes."
            )
        try:
            decoded = json.loads(stdout.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise StrategySandboxError("Strategy sandbox returned invalid JSON.") from exc
        return validate_output(decoded, expected_length=len(request.prices))

    @staticmethod
    def _stderr_excerpt(stderr: bytes | None) -> str:
        if not stderr:
            return ""
        text = stderr.decode("utf-8", errors="replace").strip()
        return text[:MAX_STDERR_CHARS]
