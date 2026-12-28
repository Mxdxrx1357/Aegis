"""Strategy sandbox harness (ADR 0007, ADR 0010 and ADR 0051).

Reads one JSON request from stdin::

    {"code": "...", "prices": [100.0, 101.0], "parameters": {}, "state": {}}

``state`` is optional and defaults to ``{}``. The strategy code defines
``generate_signals(prices, parameters)`` or, when it wants state between
runs, ``generate_signals(prices, parameters, state)``. It returns either a
list of signals or an object::

    {"signals": [0, 1], "state": {"last": 101.0}}

Each signal is -1 (short), 0 (flat) or 1 (long), one per price. The returned
state is optional, must be a JSON object and is at most 4096 bytes as compact
JSON.

Writes one JSON object to stdout::

    {"signals": [0, 1]}

with ``"state"`` added only when the strategy returned state. On any failure
it writes a short message to stderr and exits with code 1. The harness runs
inside the sandbox container, never in Django or a test that touches the
database.
"""

import copy
import inspect
import json
import math
import sys

SIGNAL_VALUES = (-1, 0, 1)
STATE_MAX_BYTES = 4096


def _fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def _validate_state(state, label: str) -> dict:
    if not isinstance(state, dict):
        _fail(f"{label} must be a JSON object.")
    try:
        encoded = json.dumps(
            state, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
    except (TypeError, ValueError):
        _fail(f"{label} must contain only JSON values.")
    if json.loads(encoded) != state:
        _fail(f"{label} must use string keys and plain JSON values with finite numbers.")
    if len(encoded.encode("utf-8")) > STATE_MAX_BYTES:
        _fail(f"{label} exceeds the {STATE_MAX_BYTES} byte limit.")
    return json.loads(encoded)


def _parse_request(raw: str) -> tuple[str, list[float], dict, dict]:
    try:
        payload = json.loads(raw)
    except ValueError:
        _fail("Request is not valid JSON.")
    if not isinstance(payload, dict):
        _fail("Request must be a JSON object.")
    code = payload.get("code")
    prices = payload.get("prices")
    parameters = payload.get("parameters", {})
    state = payload.get("state", {})
    if not isinstance(code, str) or not code.strip():
        _fail("'code' must be a non-empty string.")
    if not isinstance(prices, list) or not prices:
        _fail("'prices' must be a non-empty list.")
    clean_prices: list[float] = []
    for value in prices:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            _fail("'prices' must contain numbers only.")
        number = float(value)
        if not math.isfinite(number) or number <= 0:
            _fail("'prices' must contain finite positive numbers only.")
        clean_prices.append(number)
    if not isinstance(parameters, dict):
        _fail("'parameters' must be a JSON object.")
    clean_state = _validate_state(state, "'state'")
    return code, clean_prices, parameters, clean_state


def _validate_signals(signals, expected_length: int) -> list[int]:
    if not isinstance(signals, list):
        _fail("generate_signals must return a list.")
    if len(signals) != expected_length:
        _fail("generate_signals must return one signal per price.")
    clean: list[int] = []
    for value in signals:
        if isinstance(value, bool) or not isinstance(value, int) or value not in SIGNAL_VALUES:
            _fail("signals must contain only -1, 0 or 1.")
        clean.append(value)
    return clean


def _accepts_state(generate_signals) -> bool:
    """Whether the strategy explicitly declares a ``state`` parameter.

    A bare ``**kwargs`` does not count: a strategy written for the old
    two-argument contract must keep receiving two arguments.
    """
    try:
        signature = inspect.signature(generate_signals)
    except (TypeError, ValueError):
        return False
    parameter = signature.parameters.get("state")
    return parameter is not None and parameter.kind in (
        inspect.Parameter.POSITIONAL_OR_KEYWORD,
        inspect.Parameter.KEYWORD_ONLY,
    )


def main() -> None:
    raw = sys.stdin.read()
    code, prices, parameters, state = _parse_request(raw)

    namespace: dict = {"__name__": "aegis_strategy"}
    try:
        compiled = compile(code, "<strategy>", "exec")
        exec(compiled, namespace)  # noqa: S102 - runs inside the sandbox container.
    except Exception as exc:
        _fail(f"Strategy failed to load: {type(exc).__name__}: {exc}")

    generate_signals = namespace.get("generate_signals")
    if not callable(generate_signals):
        _fail("Strategy must define generate_signals(prices, parameters).")

    try:
        if _accepts_state(generate_signals):
            output = generate_signals(
                list(prices), dict(parameters), state=copy.deepcopy(state)
            )
        else:
            output = generate_signals(list(prices), dict(parameters))
    except Exception as exc:
        _fail(f"Strategy failed: {type(exc).__name__}: {exc}")

    returned_state = None
    if isinstance(output, dict):
        unknown = sorted(str(key) for key in output if key not in ("signals", "state"))
        if unknown:
            _fail("generate_signals returned unknown keys: " + ", ".join(unknown) + ".")
        if "signals" not in output:
            _fail("generate_signals must return signals or an object with 'signals'.")
        raw_signals = output["signals"]
        if "state" in output:
            returned_state = _validate_state(output["state"], "returned 'state'")
    else:
        raw_signals = output

    clean = _validate_signals(raw_signals, len(prices))
    result: dict = {"signals": clean}
    if returned_state is not None:
        result["state"] = returned_state
    json.dump(result, sys.stdout, allow_nan=False)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
