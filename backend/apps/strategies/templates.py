"""Built-in strategy templates.

Templates are read-only starting points. Cloning a template creates a normal
workspace strategy with version 1, so the result is fully editable afterwards.
"""

from __future__ import annotations

TEMPLATES: list[dict] = [
    {
        "id": "momentum",
        "name": "Momentum",
        "description": "Simple moving-average crossover trend follower.",
        "code": (
            "def generate_signals(prices, parameters):\n"
            "    fast = int(parameters.get(\"fast\", 5))\n"
            "    slow = int(parameters.get(\"slow\", 20))\n"
            "    signals = [0] * len(prices)\n"
            "    for index in range(slow, len(prices)):\n"
            "        fast_average = sum(prices[index - fast + 1:index + 1]) / fast\n"
            "        slow_average = sum(prices[index - slow + 1:index + 1]) / slow\n"
            "        signals[index] = 1 if fast_average > slow_average else 0\n"
            "    return signals\n"
        ),
        "parameters": {"fast": 5, "slow": 20},
    },
    {
        "id": "mean-reversion",
        "name": "Mean Reversion",
        "description": "Buy when price is below its moving average, sell when above.",
        "code": (
            "def generate_signals(prices, parameters):\n"
            "    window = int(parameters.get(\"window\", 20))\n"
            "    signals = [0] * len(prices)\n"
            "    for index in range(window, len(prices)):\n"
            "        average = sum(prices[index - window + 1:index + 1]) / window\n"
            "        signals[index] = -1 if prices[index] > average else 1\n"
            "    return signals\n"
        ),
        "parameters": {"window": 20},
    },
    {
        "id": "buy-and-hold",
        "name": "Buy and Hold",
        "description": "Always long after the first bar.",
        "code": (
            "def generate_signals(prices, parameters):\n"
            "    return [0] + [1] * (len(prices) - 1)\n"
        ),
        "parameters": {},
    },
]


def get_template(template_id: str) -> dict | None:
    for template in TEMPLATES:
        if template["id"] == template_id:
            return template
    return None


def list_templates() -> list[dict]:
    return [dict(template) for template in TEMPLATES]