"""Strategy runner interface and request/result checks.

A strategy version runs only through a ``StrategyRunner``. The runner receives
validated data and returns validated signals. The Docker sandbox runner lives
in ``apps.strategies.sandbox``. Tests use ``FakeStrategyRunner``, which never
executes strategy code. See ADR 0007 and ADR 0010.
"""

import json
import logging
import math
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from .models import SandboxRunRecord, StrategyVersion

logger = logging.getLogger(__name__)

SIGNAL_VALUES = (-1, 0, 1)
# What started a run. An empty trigger means the caller did not say.
RUN_TRIGGERS = tuple(SandboxRunRecord.Trigger.values)
# Largest state object, as canonical compact JSON in UTF-8 bytes.
STATE_MAX_BYTES = 4096
# Runs that read the version's stored state and save the returned state.
# Manual API runs and backtests stay isolated so they cannot change or depend
# on what live links have saved.
STATEFUL_TRIGGERS = ("paper", "broker", "schedule")
STATE_MODES = ("isolated", "read_write")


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
    state: dict = field(default_factory=dict)

    def to_payload(self) -> dict:
        payload = {
            "code": self.code,
            "prices": self.prices,
            "parameters": self.parameters,
        }
        # An empty state is left out so runs without state keep the old
        # three-key payload and old sandbox images keep working.
        if self.state:
            payload["state"] = self.state
        return payload


@dataclass(frozen=True)
class StrategyRunResult:
    """Validated output of one strategy run.

    ``signals`` has one entry per price: -1 short, 0 flat, 1 long. ``state``
    is the state object the strategy returned, or None when it returned
    signals only (keep any stored state).
    """

    signals: list[int]
    state: dict | None = None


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


def _check_state(state, error_cls) -> dict:
    """Validate a state object and return its JSON round-tripped copy."""
    if not isinstance(state, dict):
        raise error_cls("state must be a JSON object.")
    try:
        encoded = json.dumps(
            state, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
    except (TypeError, ValueError) as exc:
        raise error_cls("state must contain only JSON values.") from exc
    if json.loads(encoded) != state:
        raise error_cls(
            "state must use string keys and plain JSON values with finite numbers."
        )
    if len(encoded.encode("utf-8")) > STATE_MAX_BYTES:
        raise error_cls(
            f"state exceeds the {STATE_MAX_BYTES} byte limit."
        )
    return json.loads(encoded)


def validate_state(state) -> dict:
    """Return a state object for a run request. ``None`` means empty state."""
    if state is None:
        return {}
    return _check_state(state, StrategyInputError)


def validate_output_state(state) -> dict:
    """Return a state object returned by a run, or raise ``StrategyOutputError``."""
    return _check_state(state, StrategyOutputError)


def state_mode_for_trigger(trigger: str) -> str:
    """Return the state policy for a trigger: live links persist, others do not."""
    return "read_write" if trigger in STATEFUL_TRIGGERS else "isolated"


def build_request(
    *,
    code,
    prices,
    parameters=None,
    workspace_id=None,
    strategy_version_id=None,
    trigger="",
    state=None,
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
        state=validate_state(state),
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
        state=request.state,
    )


def validate_output(payload, *, expected_length: int) -> StrategyRunResult:
    """Check parsed sandbox output and return a ``StrategyRunResult``.

    The payload must be a JSON object with ``signals`` and optionally
    ``state``. ``signals`` must have one entry per price, and each entry must
    be -1, 0 or 1. ``state``, when present, must be a JSON object within the
    state size limit; when absent the stored state is left unchanged.
    """
    if not isinstance(payload, dict):
        raise StrategyOutputError("Strategy output must be a JSON object.")
    unknown = sorted(str(key) for key in payload if key not in ("signals", "state"))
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
    state = None
    if "state" in payload:
        state = validate_output_state(payload["state"])
    return StrategyRunResult(signals=list(signals), state=state)


class FakeStrategyRunner:
    """In-memory runner for tests and local development.

    It never executes strategy code. It returns the configured signals, or
    flat (0) signals for every price, and records each request it receives.
    If ``error`` is set, ``run`` raises it.
    """

    def __init__(self, signals=None, error: Exception | None = None, state=None):
        self.signals = list(signals) if signals is not None else None
        self.error = error
        self.state = state
        self.calls: list[StrategyRunRequest] = []

    def run(self, request: StrategyRunRequest) -> StrategyRunResult:
        request = validate_request(request)
        self.calls.append(request)
        if self.error is not None:
            raise self.error
        signals = self.signals if self.signals is not None else [0] * len(request.prices)
        output = {"signals": signals}
        if self.state is not None:
            output["state"] = self.state
        return validate_output(output, expected_length=len(request.prices))


def run_strategy_version(
    *,
    version: StrategyVersion,
    prices,
    runner: StrategyRunner,
    parameters: Mapping | None = None,
    trigger: str = "api",
    state_mode: str | None = None,
) -> StrategyRunResult:
    """Validate inputs for ``version`` and run it through ``runner``.

    ``parameters`` overrides the version's default parameters key by key.
    ``trigger`` names what started the run (see ``RUN_TRIGGERS``) and is
    recorded on the run record. Input errors are raised before the runner is
    called.

    State handling follows ``state_mode``. ``read_write`` gives the run the
    version's stored state and saves the state it returns; ``isolated`` gives
    the run an empty state and ignores any returned state. When ``state_mode``
    is not given, paper, broker and schedule runs are ``read_write`` and other
    triggers are ``isolated``.
    """
    merged = dict(version.parameters or {})
    if parameters is not None:
        if not isinstance(parameters, Mapping):
            raise StrategyInputError("parameters must be a JSON object.")
        merged.update(parameters)
    trigger = validate_trigger(trigger)
    mode = state_mode_for_trigger(trigger) if state_mode is None else state_mode
    if mode not in STATE_MODES:
        raise StrategyInputError(
            "state_mode must be one of: " + ", ".join(STATE_MODES) + "."
        )

    from . import state as state_store

    stored_state: dict = {}
    stored_revision = 0
    if mode == "read_write":
        stored_state, stored_revision = state_store.load_state(version.pk)
    request = build_request(
        code=version.code,
        prices=prices,
        parameters=merged,
        workspace_id=str(version.strategy.workspace_id),
        strategy_version_id=str(version.pk),
        trigger=trigger,
        state=stored_state,
    )
    from .concurrency import sandbox_run_slot

    with sandbox_run_slot(version.strategy.workspace_id):
        result = runner.run(request)
    if mode == "read_write" and result.state is not None:
        saved = state_store.save_state(
            version.pk, result.state, expected_revision=stored_revision
        )
        if not saved:
            logger.warning(
                "State for strategy version %s changed during a run; "
                "the newer state was kept.",
                version.pk,
            )
    return result
