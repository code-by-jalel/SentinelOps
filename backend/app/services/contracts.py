import json
import os
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[3]
def read_schema(env_name: str, filename: str) -> dict:
    path = Path(os.getenv(env_name, ROOT / "shared" / "schemas" / filename))
    return json.loads(path.read_text(encoding="utf-8"))

EVENT_SCHEMA = read_schema("EVENT_SCHEMA_PATH", "event.schema.json")
ANALYSIS_REQUEST_SCHEMA = read_schema("ANALYSIS_REQUEST_SCHEMA", "analysis-request.schema.json")
ANALYSIS_RESPONSE_SCHEMA = read_schema("ANALYSIS_RESPONSE_SCHEMA", "analysis-response.schema.json")
REGISTRY = Registry().with_resource(EVENT_SCHEMA["$id"], Resource.from_contents(EVENT_SCHEMA))
REQUEST_VALIDATOR = Draft202012Validator(ANALYSIS_REQUEST_SCHEMA, format_checker=FormatChecker(), registry=REGISTRY)
RESPONSE_VALIDATOR = Draft202012Validator(ANALYSIS_RESPONSE_SCHEMA, format_checker=FormatChecker())

def validate_analysis_request(payload: dict) -> str | None:
    errors = sorted(REQUEST_VALIDATOR.iter_errors(payload), key=lambda error: list(error.path))
    return "; ".join(f"{'.'.join(map(str, error.path)) or 'request'}: {error.message}" for error in errors) or None

def validate_analysis_response(payload: dict) -> str | None:
    errors = sorted(RESPONSE_VALIDATOR.iter_errors(payload), key=lambda error: list(error.path))
    return "; ".join(f"{'.'.join(map(str, error.path)) or 'response'}: {error.message}" for error in errors) or None
