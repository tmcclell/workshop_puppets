from pathlib import Path
from typing import Any

from workshop_puppets.errors import WorkshopError
from workshop_puppets.jsonio import read_json
from workshop_puppets.schema_subset import validate_schema_subset


def schema_directory(root: Path) -> Path:
    return root / "schemas"


def load_schema(root: Path, name: str) -> dict[str, Any]:
    path = schema_directory(root) / name
    return read_json(path)


def validate_document(
    root: Path,
    value: dict[str, Any],
    schema_name: str,
    *,
    source: str,
) -> None:
    schema = load_schema(root, schema_name)
    try:
        from jsonschema import Draft202012Validator, FormatChecker
    except ModuleNotFoundError as exc:
        if exc.name != "jsonschema":
            raise
        fallback_errors = validate_schema_subset(value, schema)
        errors = [
            {
                "path": "/" + "/".join(parts),
                "message": message,
            }
            for parts, message in fallback_errors
        ]
    else:
        validator = Draft202012Validator(
            schema,
            format_checker=FormatChecker(),
        )
        errors = [
            {
                "path": "/" + "/".join(str(part) for part in error.absolute_path),
                "message": error.message,
            }
            for error in sorted(
                validator.iter_errors(value),
                key=lambda item: (
                    [str(part) for part in item.absolute_path],
                    item.message,
                ),
            )
        ]
    if not errors:
        return
    raise WorkshopError(
        f"{source} does not satisfy {schema_name}.",
        code="schema_validation_failed",
        details={"source": source, "schema": schema_name, "issues": errors},
    )


def validate_json_file(root: Path, path: Path, schema_name: str) -> dict[str, Any]:
    value = read_json(path)
    validate_document(root, value, schema_name, source=str(path))
    return value
