"""Contract check for the tests: the REAL shared/schemas/event.schema.json, validated exactly
like backend/app/services/events.py does (Draft 2020-12 + FormatChecker)."""
import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

SCHEMA_PATH = Path(__file__).resolve().parents[2] / "shared" / "schemas" / "event.schema.json"
_VALIDATOR = Draft202012Validator(json.loads(SCHEMA_PATH.read_text(encoding="utf-8")),
                                  format_checker=FormatChecker())


def assert_valid_event(event: dict) -> None:
    errors = [e.message for e in _VALIDATOR.iter_errors(event)]
    assert not errors, f"event breaks the shared schema: {errors}\n{event}"


def assert_invalid_event(event: dict) -> None:
    assert list(_VALIDATOR.iter_errors(event)), f"event unexpectedly valid: {event}"
