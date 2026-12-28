"""Strategy runner interface and request/result checks.

A strategy version runs only through a ``StrategyRunner``. The runner receives
validated data and returns validated signals. The Docker sandbox runner lives
in ``apps.strategies.sandbox``. Tests use ``FakeStrategyRunner``, which never
executes strategy code. See ADR 0007 and ADR 0010.
"""

import json
import math
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from .models import SandboxRunRecord, StrategyVersion

SIGNAL_VALUES = (-1, 0, 1)
# What started a run. An empty trigger means the caller did not say.
RUN_TRIGGERS = tuple(SandboxRunRecord.Trigger.values)


class StrategyRunnerError(RuntimeError):
    """Base error for a strategy run."""


class StrategyInputError(StrategyRunnerError):
    """The run input is not valid."""


class StrategyOutputError(StrategyRunnerError):
    """The run output does not match the contract."""


class StrategySandboxError(StrategyRunnerError):
    """The sandbox could not run the strategy or returned an unusable answer."""


SANDBOX_CONCURRENCY_MESSAGE = "Too many sandbox runs for this workspace. Try again later."


class StrategyConcurrencyError(StrategyRunnerError):
    """The workspace already has the maximum number of sandbox runs active."""


@dataclass(frozen=True)
class StrategyRunRequest:
    """Validated input for one strategy run.

    ``to_payload`` is what the sandbox sees (code, prices, parameters only).
    ``workspace_id``, ``strategy_version_id`` and ``trigger`` are routing and
    attribution metadata: the runner service records them on the run record
    and never passes them to strategy code.
    """

    code: str
    prices: list[float]
    parameters: dict
    workspace_id: str | None = None
    strategy_version_id: str | None = None
    trigger: str = ""

    def to_payload(self) -> dict:
        return {"code": self.code, "prices": self.prices, "parameters": self.parameters}


@dataclass(frozen=True)
class StrategyRunResult:
    """Validated output of one strategy run.

    ``signals`` has one entry per price: -1 short, 0 flat, 1 long.
    """

    signals: list[int]


class StrategyRunner(Protocol):
    """Interface for running one validated strategy request."""

    def run(self, request: StrategyRunRequest) -> StrategyRunResult: ...


def validate_prices(prices) -> list[float]:
    """Return prices as a non-empty list of finite positive floats."""
    if isinstance(prices, (str, bytes)) or not isinstance(prices, Sequence):
        raise StrategyInputError("prices must be a sequence of numbers.")
    if len(prices) == 0:
        raise StrategyInputError("prices must not be empty.")
    result: list[float] = []
    for index, value in enumerate(prices):
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise StrategyInputError(f"prices[{index}] must be a number.")
        number = float(value)
        if not math.isfinite(number):
            raise StrategyInputError(f"prices[{index}] must be finite.")
        if number <= 0:
            raise StrategyInputError(f"prices[{index}] must be greater than zero.")
        result.append(number)
    return result


def validate_parameters(parameters) -> dict:
    """Return parameters as a JSON object with string keys and finite numbers."""
    if not isinstance(parameters, dict):
        raise StrategyInputError("parameters must be a JSON object.")
    try:
        encoded = json.dumps(parameters, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise StrategyInputError("parameters must contain only JSON values.") from exc
    if json.loads(encoded) != parameters:
        raise StrategyInputError(
            "parameters must use string keys and plain JSON values with finite numbers."
        )
    return parameters


def build_request(
    *,
    code,
    prices,
    parameters=None,
    workspace_id=None,
    strategy_version_id=None,
    trigger="",
) -> StrategyRunRequest:
    """Validate and normalise one strategy run request."""
    if not isinstance(code, str) or not code.strip():
        raise StrategyInputError("code must be a non-empty string.")
    if workspace_id is not None and not isinstance(workspace_id, str):
        raise StrategyInputError("workspace_id must be a string.")
    if strategy_version_id is not None:
        if not isinstance(strategy_version_id, str):
            raise StrategyInputError("strategy_version_id must be a string.")
        try:
            strategy_version_id = str(uuid.UUID(strategy_version_id))
        except ValueError:
            raise StrategyInputError(
                "strategy_version_id must be a valid UUID."
            ) from None
    return StrategyRunRequest(
        code=code,
        prices=validate_prices(prices),
        parameters=validate_parameters({} if parameters is None else parameters),
        workspace_id=workspace_id,
        strategy_version_id=strategy_version_id,
        trigger=validate_trigger(trigger),
    )


def validate_trigger(trigger) -> str:
    """Return a run trigger, allowing empty for an unspecified caller."""
    if trigger is None:
        return ""
    if not isinstance(trigger, str) or trigger not in ("", *RUN_TRIGGERS):
        raise StrategyInputError(
            "trigger must be one of: " + ", ".join(RUN_TRIGGERS) + "."
        )
    return trigger


def validate_request(request: StrategyRunRequest) -> StrategyRunRequest:
    """Re-check a request passed directly to a runner."""
    if not isinstance(request, StrategyRunRequest):
        raise StrategyInputError("request must be a StrategyRunRequest.")
    return build_request(
        code=request.code,
        prices=request.prices,
        parameters=request.parameters,
        workspace_id=request.workspace_id,
        strategy_version_id=request.strategy_version_id,
        trigger=request.trigger,
    )


def validate_output(payload, *, expected_length: int) -> StrategyRunResult:
    """Check parsed sandbox output and return a ``StrategyRunResult``.

    The payload must be a JSON object with exactly one key, ``signals``. That
    list must have one entry per price, and each entry must be -1, 0 or 1.
    """
    if not isinstance(payload, dict):
        raise StrategyOutputError("Strategy output must be a JSON object.")
    unknown = sorted(str(key) for key in payload if key != "signals")
    if unknown:
        raise StrategyOutputError(
            f"Strategy output has unknown keys: {', '.join(unknown)}."
        )
    if "signals" not in payload:
        raise StrategyOutputError("Strategy output must contain 'signals'.")
    signals = payload["signals"]
    if not isinstance(signals, list):
        raise StrategyOutputError("'signals' must be a list.")
    if len(signals) != expected_length:
        raise StrategyOutputError(
            f"'signals' must have {expected_length} entries, one per price."
        )
    for index, value in enumerate(signals):
        if isinstance(value, bool) or not isinstance(value, int) or value not in SIGNAL_VALUES:
            raise StrategyOutputError(f"signals[{index}] must be -1, 0 or 1.")
    return StrategyRunResult(signals=list(signals))


class FakeStrategyRunner:
    """In-memory runner for tests and local development.

    It never executes strategy code. It returns the configured signals, or
    flat (0) signals for every price, and records each request it receives.
    If ``error`` is set, ``run`` raises it.
    """

    def __init__(self, signals=None, error: Exception | None = None):
        self.signals = list(signals) if signals is not None else None
        self.error = error
        self.calls: list[StrategyRunRequest] = []

    def run(self, request: StrategyRunRequest) -> StrategyRunResult:
        request = validate_request(request)
        self.calls.append(request)
        if self.error is not None:
            raise self.error
        signals = self.signals if self.signals is not None else [0] * len(request.prices)
        return validate_output({"signals": signals}, expected_length=len(request.prices))


def run_strategy_version(
    *,
    version: StrategyVersion,
    prices,
    runner: StrategyRunner,
    parameters: Mapping | None = None,
    trigger: str = "api",
) -> StrategyRunResult:
    """Validate inputs for ``version`` and run it through ``runner``.

    ``parameters`` overrides the version's default parameters key by key.
    ``trigger`` names what started the run (see ``RUN_TRIGGERS``) and is
    recorded on the run record. Input errors are raised before the runner is
    called.
    """
    merged = dict(version.parameters or {})
    if parameters is not None:
        if not isinstance(parameters, Mapping):
            raise StrategyInputError("parameters must be a JSON object.")
        merged.update(parameters)
    request = build_request(
        code=version.code,
        prices=prices,
        parameters=merged,
        workspace_id=str(version.strategy.workspace_id),
        strategy_version_id=str(version.pk),
        trigger=trigger,
    )
    from .concurrency import sandbox_run_slot

    with sandbox_run_slot(version.strategy.workspace_id):
        return runner.run(request)
