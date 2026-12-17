"""Strategy sandbox harness (ADR 0007 and ADR 0010).

Reads one JSON request from stdin::

    {"code": "...", "prices": [100.0, 101.0], "parameters": {}}

The strategy code must define ``generate_signals(prices, parameters)`` and
return one signal per price: -1 (short), 0 (flat) or 1 (long).

Writes one JSON object to stdout::

    {"signals": [0, 1]}

On any failure it writes a short message to stderr and exits with code 1.
The harness runs inside the sandbox container, never in Django or a test that
touches the database.
"""

import json
import math
import sys

SIGNAL_VALUES = (-1, 0, 1)


def _fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def _parse_request(raw: str) -> tuple[str, list[float], dict]:
    try:
        payload = json.loads(raw)
    except ValueError:
        _fail("Request is not valid JSON.")
    if not isinstance(payload, dict):
        _fail("Request must be a JSON object.")
    code = payload.get("code")
    prices = payload.get("prices")
    parameters = payload.get("parameters", {})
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
    return code, clean_prices, parameters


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


def main() -> None:
    raw = sys.stdin.read()
    code, prices, parameters = _parse_request(raw)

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
        signals = generate_signals(list(prices), dict(parameters))
    except Exception as exc:
        _fail(f"Strategy failed: {type(exc).__name__}: {exc}")

    clean = _validate_signals(signals, len(prices))
    json.dump({"signals": clean}, sys.stdout, allow_nan=False)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
