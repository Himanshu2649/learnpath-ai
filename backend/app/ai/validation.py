"""Our validation layer: the source of truth for AI output (PRD §15 "validate AI output against
a JSON schema and reject anything that doesn't match").

Two gates, both required:
1. JSON Schema (app/ai/output_schemas/*.json): shape and types, checked with jsonschema.
2. PRD rules (pure functions in services/, e.g. "summary is 80–150 words"): things a schema
   can't express well. They raise ValueError with the reasons.
"""

import json
from functools import cache
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMAS = Path(__file__).parent / "output_schemas"


@cache
def schema(name: str) -> dict:
    return json.loads((SCHEMAS / f"{name}.json").read_text())


@cache
def _validator(name: str) -> Draft202012Validator:
    Draft202012Validator.check_schema(schema(name))   # a broken schema file fails loudly
    return Draft202012Validator(schema(name))


def missing_fields(name: str, data: object) -> list[str]:
    """Names of required properties the output left out (schema names, never generated text)."""
    missing = set()
    for error in _validator(name).iter_errors(data):
        if error.validator == "required" and isinstance(error.instance, dict):
            prefix = "/".join(map(str, error.absolute_path))
            missing.update(f"{prefix}/{field}" if prefix else field
                           for field in error.validator_value if field not in error.instance)
    return sorted(missing)


def schema_errors(name: str, data: object) -> list[str]:
    """Where `data` breaks the schema, e.g. ["summary: is a required property"].
    Messages name the location, not the (untrusted) generated text."""
    errors = sorted(_validator(name).iter_errors(data), key=lambda e: list(e.absolute_path))
    return [f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.validator} failed"
            for e in errors]
