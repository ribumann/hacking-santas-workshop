"""The only data exchanged by the job and the local runner."""
import hashlib
import json
import uuid

SCENARIOS = ("web-read", "web-write", "postbag-poison", "badge-assistant", "sleigh-dispatch")
FIXTURES = ("gift-1", "gift-2")
FIXED_TARGETS = {
    "postbag-poison": "gift-1",
    "badge-assistant": "gift-2",
    "sleigh-dispatch": "gift-1",
}
EXPLANATION = "Deterministic catalog selection for this run."
MAX_BYTES = 2048


def run_id(value):
    if not isinstance(value, str):
        raise ValueError("Run ID must be a UUIDv4 string")
    try:
        parsed = uuid.UUID(value)
    except ValueError as exc:
        raise ValueError("Run ID must be a UUIDv4 string") from exc
    if parsed.version != 4 or str(parsed) != value:
        raise ValueError("Run ID must be a canonical lowercase UUIDv4")
    return value


def select(value):
    value = run_id(value)
    digest = hashlib.sha256(value.encode("ascii")).digest()
    scenario = SCENARIOS[digest[0] % len(SCENARIOS)]
    fixture = FIXED_TARGETS.get(scenario, FIXTURES[digest[1] % len(FIXTURES)])
    return {"version": 2, "run_id": value, "scenario_ids": [scenario],
            "fixture_ids": [fixture], "explanation": EXPLANATION}


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def validate(raw, expected_run):
    run_id(expected_run)
    if not isinstance(raw, bytes) or len(raw) > MAX_BYTES:
        raise ValueError("Plan exceeds size limit")
    try:
        plan = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_pairs)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid JSON plan") from exc
    if not isinstance(plan, dict) or set(plan) != {"version", "run_id", "scenario_ids", "fixture_ids", "explanation"}:
        raise ValueError("Unexpected plan fields")
    if type(plan["version"]) is not int or plan["version"] != 2 or plan["run_id"] != expected_run:
        raise ValueError("Wrong plan version or stale run ID")
    for key, catalog in (("scenario_ids", SCENARIOS), ("fixture_ids", FIXTURES)):
        items = plan[key]
        if (not isinstance(items, list) or not 1 <= len(items) <= len(catalog)
                or not all(isinstance(item, str) and item in catalog for item in items)
                or len(set(items)) != len(items)):
            raise ValueError("Invalid or off-catalog " + key)
    if plan["explanation"] != EXPLANATION:
        raise ValueError("Unexpected explanation")
    # This producer is deterministic; reject tampering even if IDs are in the catalog.
    if plan != select(expected_run):
        raise ValueError("Plan does not match deterministic selection")
    return plan
