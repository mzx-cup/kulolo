"""Stable, human-readable snapshot of the public scenario catalog.

The registry owns one final SCENARIOS list. This helper serializes every field
that the frontend/runner receives, with stable tokens for module objects,
factory closures and suggestion instances instead of memory addresses.

Run ``python -m tests.registry_snapshot --write`` only for an intentional
catalog change; review the JSON diff so both runtime data and ordering changes
are explicit.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import types
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT_PATH = Path(__file__).with_name("scenarios_snapshot.json")
SCHEMA = 1


def canonicalize(value: Any) -> Any:
    """Convert a catalog value to deterministic JSON-compatible data."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, types.ModuleType):
        return {"$module": value.__name__}
    if isinstance(value, types.FunctionType):
        closure = []
        for cell in value.__closure__ or ():
            try:
                closure.append(canonicalize(cell.cell_contents))
            except ValueError:  # empty cell
                closure.append({"$empty_cell": True})
        return {"$function": value.__qualname__, "closure": closure}
    if isinstance(value, dict):
        return {str(key): canonicalize(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [canonicalize(item) for item in value]
    if isinstance(value, (set, frozenset)):
        return {"$set": sorted((canonicalize(item) for item in value), key=repr)}
    if hasattr(value, "__dict__"):
        return {
            "$object": type(value).__qualname__,
            "attrs": {key: canonicalize(item) for key, item in vars(value).items() if not key.startswith("_")},
        }
    raise TypeError(f"catalog snapshot cannot serialize {type(value).__name__}: {value!r}")


def snapshot_payload(scenarios: list[dict[str, Any]]) -> dict[str, Any]:
    canonical = canonicalize(list(scenarios))
    encoded = json.dumps(canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {
        "schema": SCHEMA,
        "scenario_count": len(canonical),
        "sha256": hashlib.sha256(encoded.encode("utf-8")).hexdigest(),
        "scenarios": canonical,
    }


def dump_snapshot(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def load_snapshot(path: Path = SNAPSHOT_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def first_mismatch(expected: Any, actual: Any, path: str = "scenarios") -> str | None:
    """Return a short location to make a failed whole-catalog comparison readable."""
    if type(expected) is not type(actual):
        return f"{path}: type {type(expected).__name__} != {type(actual).__name__}"
    if isinstance(expected, dict):
        if expected.keys() != actual.keys():
            missing = sorted(expected.keys() - actual.keys())
            extra = sorted(actual.keys() - expected.keys())
            return f"{path}: keys differ; missing={missing}, extra={extra}"
        for key in expected:
            found = first_mismatch(expected[key], actual[key], f"{path}.{key}")
            if found:
                return found
        return None
    if isinstance(expected, list):
        if len(expected) != len(actual):
            return f"{path}: length {len(expected)} != {len(actual)}"
        for index, (left, right) in enumerate(zip(expected, actual)):
            found = first_mismatch(left, right, f"{path}[{index}]")
            if found:
                return found
        return None
    if expected != actual:
        left = repr(expected)
        right = repr(actual)
        if len(left) > 160:
            left = left[:157] + "..."
        if len(right) > 160:
            right = right[:157] + "..."
        return f"{path}: {left} != {right}"
    return None


def current_payload() -> dict[str, Any]:
    from app.runtime.registry import SCENARIOS
    return snapshot_payload(SCENARIOS)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="replace the snapshot with the current registry")
    args = parser.parse_args(argv)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    payload = current_payload()
    if args.write:
        SNAPSHOT_PATH.write_text(dump_snapshot(payload), encoding="utf-8", newline="\n")
        print(f"snapshot: {payload['scenario_count']} scenarios, sha256 {payload['sha256']}")
        return 0
    expected = load_snapshot()
    mismatch = first_mismatch(expected, payload)
    if mismatch or expected.get("sha256") != payload.get("sha256"):
        print(mismatch or "snapshot sha256 mismatch")
        return 1
    print(f"snapshot ok: {payload['scenario_count']} scenarios, sha256 {payload['sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
