import json
import math
import re
from datetime import datetime
from typing import Any
from urllib.parse import urlparse
from uuid import UUID


def _matches_type(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return True


def _format_matches(value: str, name: str) -> bool:
    if name == "date-time":
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return False
        return parsed.tzinfo is not None
    if name == "uri":
        try:
            parsed = urlparse(value)
        except ValueError:
            return False
        return parsed.scheme in {"https", "http"} and bool(parsed.netloc)
    if name == "uuid":
        try:
            UUID(value)
        except ValueError:
            return False
        return True
    return True


def _json_equal(left: Any, right: Any) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left is right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return left == right
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            _json_equal(left_item, right_item)
            for left_item, right_item in zip(left, right, strict=True)
        )
    if isinstance(left, dict) and isinstance(right, dict):
        return set(left) == set(right) and all(
            _json_equal(left[key], right[key]) for key in left
        )
    return type(left) is type(right) and left == right


def _path(path: tuple[str, ...], value: str) -> tuple[str, ...]:
    return (*path, value)


def validate_schema_subset(
    value: Any,
    schema: dict[str, Any],
    path: tuple[str, ...] = (),
) -> list[tuple[tuple[str, ...], str]]:
    errors: list[tuple[tuple[str, ...], str]] = []
    expected_type = schema.get("type")
    type_names = [expected_type] if isinstance(expected_type, str) else expected_type
    if type_names and not any(_matches_type(value, item) for item in type_names):
        errors.append(
            (
                path,
                f"is not of type {' or '.join(type_names)}",
            )
        )
        return errors
    if "const" in schema and not _json_equal(value, schema["const"]):
        errors.append((path, f"must equal {schema['const']!r}"))
    if "enum" in schema and not any(
        _json_equal(value, candidate) for candidate in schema["enum"]
    ):
        errors.append((path, f"must be one of {schema['enum']!r}"))
    if isinstance(value, dict):
        required = schema.get("required", [])
        for name in required:
            if name not in value:
                errors.append((path, f"is missing required property {name!r}"))
        properties = schema.get("properties", {})
        for name, nested in value.items():
            if name in properties:
                errors.extend(
                    validate_schema_subset(nested, properties[name], _path(path, name))
                )
            else:
                additional = schema.get("additionalProperties", True)
                if additional is False:
                    errors.append((_path(path, name), "is an unexpected property"))
                elif isinstance(additional, dict):
                    errors.extend(
                        validate_schema_subset(
                            nested,
                            additional,
                            _path(path, name),
                        )
                    )
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append((path, f"must contain at least {schema['minItems']} items"))
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(
                (path, f"must contain no more than {schema['maxItems']} items")
            )
        if schema.get("uniqueItems"):
            serialized = [
                json.dumps(item, sort_keys=True, separators=(",", ":"))
                for item in value
            ]
            if len(serialized) != len(set(serialized)):
                errors.append((path, "contains duplicate items"))
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for index, item in enumerate(value):
                errors.extend(
                    validate_schema_subset(
                        item,
                        item_schema,
                        _path(path, str(index)),
                    )
                )
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(
                (path, f"must contain at least {schema['minLength']} characters")
            )
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(
                (path, f"must contain no more than {schema['maxLength']} characters")
            )
        if "pattern" in schema and re.search(schema["pattern"], value) is None:
            errors.append((path, f"does not match {schema['pattern']!r}"))
        if "format" in schema and not _format_matches(value, schema["format"]):
            errors.append((path, f"is not a valid {schema['format']}"))
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if not math.isfinite(value):
            errors.append((path, "must be a finite number"))
        if "minimum" in schema and value < schema["minimum"]:
            errors.append((path, f"must be at least {schema['minimum']}"))
        if "maximum" in schema and value > schema["maximum"]:
            errors.append((path, f"must be at most {schema['maximum']}"))
    for nested_schema in schema.get("allOf", []):
        errors.extend(validate_schema_subset(value, nested_schema, path))
    conditional = schema.get("if")
    if isinstance(conditional, dict):
        if not validate_schema_subset(value, conditional, path):
            branch = schema.get("then")
        else:
            branch = schema.get("else")
        if isinstance(branch, dict):
            errors.extend(validate_schema_subset(value, branch, path))
    return errors
