"""Track API spend per month in data/usage.json, and enforce the monthly budget."""

from __future__ import annotations

import json
import threading
from datetime import date
from pathlib import Path
from typing import Any

from server import config

_lock = threading.Lock()


def usage_file() -> Path:
    """Where the spend is stored. Read from config on each call: the benchmark changes DATA_DIR while it runs."""
    return config.DATA_DIR / "usage.json"


def cost_of(usage: Any) -> float:
    """Cost in USD of one API response's usage object (or dict)."""

    def get(name: str) -> int:
        """One token count, from a dict or from the SDK's usage object. 0 when it is missing or None."""
        value = usage.get(name, 0) if isinstance(usage, dict) else getattr(usage, name, 0)
        return int(value or 0)

    p = config.prices()
    total = (
        get("input_tokens") * p["input"]
        + get("output_tokens") * p["output"]
        + get("cache_creation_input_tokens") * p["cache_write"]
        + get("cache_read_input_tokens") * p["cache_read"]
    )
    return total / 1_000_000


def _read() -> dict:
    """The usage file: {"YYYY-MM": {"cost", "calls", "by_feature", ...}}. {} when it is missing.
    A damaged file is set aside (config.load_json); a month whose entry is not in the right form is left out."""
    data = config.load_json(usage_file(), {})
    return {
        month: {**entry, "by_feature": entry["by_feature"] if isinstance(entry.get("by_feature"), dict) else {}}
        for month, entry in data.items()
        if isinstance(entry, dict)
    }


def record(usage: Any, feature: str, today: date | None = None) -> float:
    """Add one call to this month's totals and save the file. Returns the cost of the call in USD.
    Calls to the local model and to Claude Code pass {} as usage: they are counted, and cost 0."""
    cost = cost_of(usage)
    month = (today or date.today()).strftime("%Y-%m")
    with _lock:
        data = _read()
        entry = data.setdefault(month, {"cost": 0.0, "calls": 0, "by_feature": {}})
        entry["cost"] = round(entry.get("cost", 0.0) + cost, 6)
        entry["calls"] = entry.get("calls", 0) + 1
        entry["by_feature"][feature] = round(entry["by_feature"].get(feature, 0.0) + cost, 6)
        entry["last_call_cost"] = round(cost, 6)
        config.DATA_DIR.mkdir(exist_ok=True)
        # Write a temporary file, then put it in place of the old one: a crash cannot leave half a file.
        tmp = usage_file().with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        config.replace_file(tmp, usage_file())
    return cost


def this_month(today: date | None = None) -> dict:
    """This month's cost, number of calls and cost per feature, with the budget and whether it is reached."""
    month = (today or date.today()).strftime("%Y-%m")
    with _lock:
        entry = _read().get(month, {"cost": 0.0, "calls": 0, "by_feature": {}})
    budget = config.monthly_budget_usd()
    return {
        "month": month,
        "cost": round(entry.get("cost", 0.0), 4),
        "calls": entry.get("calls", 0),
        "by_feature": entry.get("by_feature", {}),
        "last_call_cost": entry.get("last_call_cost", 0.0),
        "budget": budget,
        "over_budget": budget > 0 and entry.get("cost", 0.0) >= budget,
    }


def budget_message() -> str | None:
    """The notice to show in place of a reply when the monthly budget is reached; otherwise None."""
    state = this_month()
    if state["over_budget"]:
        return (
            f"**Monthly budget reached** (\\${state['cost']:.2f} of \\${state['budget']:.2f}). "
            "To continue, raise the monthly limit in Settings → Options."
        )
    return None
