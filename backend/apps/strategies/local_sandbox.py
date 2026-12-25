"""Local process sandbox runner for the desktop app.

The desktop app does not ship Docker or a separate runner service. It runs the
same strategy harness in a child process of the bundled backend executable.
Each run gets a clean environment, a temporary working folder, a timeout and an
output size limit. This gives process isolation, not the full kernel isolation
of the Docker sandbox (ADR 0007). Set ``SANDBOX_RUNNER_URL`` to use an external
sandbox runner instead. See ADR 0046.
"""

import json
import os
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

from .runner import (
    StrategyRunRequest,
    StrategyRunResult,
    StrategySandboxError,
    validate_output,
    validate_request,
)

HARNESS_FLAG = "--aegis-sandbox-harness"
LOCAL_TIMEOUT = 15.0
LOCAL_MAX_OUTPUT_BYTES = 1_000_000

# Environment keys that a strategy run needs to start Python on Windows.
_WINDOWS_ENV_KEYS = ("SYSTEMROOT", "SYSTEMDRIVE", "COMSPEC", "WINDIR")


def default_harness_path() -> Path:
    """Return the harness file path for the current runtime."""
    if getattr(sys, "frozen", False):
        root = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
        return root / "harness.py"
    return (
        Path(__file__).resolve().parents[3]
        / "infrastructure"
        / "docker"
        / "sandbox"
        / "harness.py"
    )


class LocalProcessSandboxRunner:
    """Run strategy code in a child process on the local machine."""

    def __init__(
        self,
        *,
        timeout: float = LOCAL_TIMEOUT,
        max_output_bytes: int = LOCAL_MAX_OUTPUT_BYTES,
        memory_limit_mb: int = 256,
        max_processes: int = 64,
        python_command: Sequence[str] | None = None,
        harness: str | Path | None = None,
    ):
        if timeout <= 0:
            raise ValueError("timeout must be greater than zero.")
        if max_output_bytes < 1:
            raise ValueError("max_output_bytes must be at least 1.")
        if memory_limit_mb < 16:
            raise ValueError("memory_limit_mb must be at least 16.")
        if max_processes < 0:
            raise ValueError("max_processes cannot be negative.")
        self.timeout = timeout
        self.max_output_bytes = max_output_bytes
        self.memory_limit_mb = memory_limit_mb
        self.max_processes = max_processes
        self.python_command = list(python_command) if python_command else [sys.executable]
        self.harness = Path(harness) if harness is not None else default_harness_path()

    def _resource_limits(self):
        """Return a pre-exec hook that caps memory, CPU time and processes."""
        if os.name == "nt":
            return None
        memory_bytes = self.memory_limit_mb * 1024 * 1024
        cpu_seconds = max(1, int(self.timeout) + 1)
        max_processes = self.max_processes

        def apply_limits():
            import resource

            resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))
            resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
            if max_processes:
                try:
                    resource.setrlimit(
                        resource.RLIMIT_NPROC, (max_processes, max_processes)
                    )
                except (ValueError, OSError):
                    pass

        return apply_limits

    def build_command(self) -> list[str]:
        if getattr(sys, "frozen", False):
            return [*self.python_command, HARNESS_FLAG]
        return [*self.python_command, str(self.harness)]

    def _environment(self, workdir: str) -> dict[str, str]:
        env = {
            "PATH": os.environ.get("PATH", ""),
            "PYTHONIOENCODING": "utf-8",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONNOUSERSITE": "1",
            "TEMP": workdir,
            "TMP": workdir,
        }
        if os.name == "nt":
            for key in _WINDOWS_ENV_KEYS:
                value = os.environ.get(key)
                if value:
                    env[key] = value
        return env

    def run(self, request: StrategyRunRequest) -> StrategyRunResult:
        request = validate_request(request)
        if not getattr(sys, "frozen", False) and not self.harness.is_file():
            raise StrategySandboxError(
                "The desktop strategy runner is not available."
            )
        payload = json.dumps(request.to_payload(), allow_nan=False).encode("utf-8")
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            with tempfile.TemporaryDirectory(prefix="aegis-sandbox-") as workdir:
                completed = subprocess.run(
                    self.build_command(),
                    input=payload,
                    capture_output=True,
                    timeout=self.timeout,
                    check=False,
                    cwd=workdir,
                    env=self._environment(workdir),
                    creationflags=creationflags,
                    preexec_fn=self._resource_limits(),
                )
        except FileNotFoundError as exc:
            raise StrategySandboxError(
                "The desktop strategy runner is not available."
            ) from exc
        except subprocess.TimeoutExpired as exc:
            raise StrategySandboxError(
                f"Strategy sandbox timed out after {self.timeout:g} seconds."
            ) from exc

        if completed.returncode != 0:
            message = f"Strategy sandbox exited with code {completed.returncode}."
            detail = _stderr_excerpt(completed.stderr)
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


def _stderr_excerpt(stderr: bytes | None, limit: int = 500) -> str:
    if not stderr:
        return ""
    text = stderr.decode("utf-8", errors="replace").strip()
    return text[:limit]
