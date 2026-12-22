import hashlib
import json
import os
from pathlib import Path
from typing import Any

from workshop_puppets.errors import WorkshopError


def _reject_nonfinite_json(token: str) -> None:
    raise WorkshopError(
        f"JSON number is not finite: {token}",
        code="invalid_json",
        details={"token": token},
    )


def _reject_duplicate_keys(
    pairs: list[tuple[str, Any]],
) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise WorkshopError(
                f"JSON object contains duplicate key {key!r}.",
                code="duplicate_json_key",
                details={"key": key},
            )
        result[key] = value
    return result


def read_json(path: Path) -> dict[str, Any]:
    try:
        with path.open(encoding="utf-8") as stream:
            value = json.load(
                stream,
                object_pairs_hook=_reject_duplicate_keys,
                parse_constant=_reject_nonfinite_json,
            )
    except FileNotFoundError as exc:
        raise WorkshopError(
            f"Required JSON file does not exist: {path}",
            code="file_not_found",
            details={"path": str(path)},
        ) from exc
    except json.JSONDecodeError as exc:
        raise WorkshopError(
            f"JSON file is invalid: {path}",
            code="invalid_json",
            details={
                "path": str(path),
                "line": exc.lineno,
                "column": exc.colno,
                "message": exc.msg,
            },
        ) from exc
    if not isinstance(value, dict):
        raise WorkshopError(
            f"JSON root must be an object: {path}",
            code="invalid_json_root",
            details={"path": str(path)},
        )
    return value


def read_json_text(text: str, *, source: str) -> dict[str, Any]:
    try:
        value = json.loads(
            text,
            object_pairs_hook=_reject_duplicate_keys,
            parse_constant=_reject_nonfinite_json,
        )
    except json.JSONDecodeError as exc:
        raise WorkshopError(
            f"JSON value is invalid: {source}",
            code="invalid_json",
            details={
                "source": source,
                "line": exc.lineno,
                "column": exc.colno,
                "message": exc.msg,
            },
        ) from exc
    if not isinstance(value, dict):
        raise WorkshopError(
            f"JSON root must be an object: {source}",
            code="invalid_json_root",
            details={"source": source},
        )
    return value


def read_json_lines(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(),
        start=1,
    ):
        if not line.strip():
            continue
        records.append(read_json_text(line, source=f"{path}:{line_number}"))
    return records


def write_json_atomic(path: Path, value: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    import tempfile

    descriptor, name = tempfile.mkstemp(
        prefix=f".{path.name}.",
        suffix=".tmp",
        dir=path.parent,
    )
    temporary = Path(name)
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
        json.dump(value, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    except FileNotFoundError as exc:
        raise WorkshopError(
            f"Required input does not exist: {path}",
            code="file_not_found",
            details={"path": str(path)},
        ) from exc
    return digest.hexdigest()


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def resolve_repository_path(
    root: Path,
    relative_path: str,
    *,
    purpose: str,
) -> Path:
    candidate = Path(relative_path)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise WorkshopError(
            f"{purpose} must be a repository-relative path: {relative_path}",
            code="unsafe_path",
            details={"path": relative_path, "purpose": purpose},
        )
    resolved_root = root.resolve()
    unresolved = resolved_root / candidate
    current = resolved_root
    for part in candidate.parts:
        current /= part
        if current.is_symlink():
            raise WorkshopError(
                f"{purpose} may not traverse a symbolic link: {relative_path}",
                code="unsafe_path",
                details={"path": relative_path, "purpose": purpose},
            )
    resolved = unresolved.resolve()
    try:
        resolved.relative_to(resolved_root)
    except ValueError as exc:
        raise WorkshopError(
            f"{purpose} escapes the repository: {relative_path}",
            code="unsafe_path",
            details={"path": relative_path, "purpose": purpose},
        ) from exc
    return resolved


def resolve_repository_entry(
    root: Path,
    path: Path,
    *,
    purpose: str,
) -> Path:
    resolved_root = root.resolve()
    absolute_path = path if path.is_absolute() else path.absolute()
    resolved_path = absolute_path.resolve()
    try:
        relative_path = resolved_path.relative_to(resolved_root)
    except ValueError as exc:
        raise WorkshopError(
            f"{purpose} must be inside the repository: {path}",
            code="unsafe_path",
            details={"path": str(path), "purpose": purpose},
        ) from exc
    current = absolute_path
    while True:
        if current.is_symlink():
            raise WorkshopError(
                f"{purpose} may not traverse a symbolic link: {path}",
                code="unsafe_path",
                details={"path": str(path), "purpose": purpose},
            )
        if current.resolve() == resolved_root:
            break
        parent = current.parent
        if parent == current:
            raise WorkshopError(
                f"{purpose} must be inside the repository: {path}",
                code="unsafe_path",
                details={"path": str(path), "purpose": purpose},
            )
        current = parent
    return resolve_repository_path(
        resolved_root,
        relative_path.as_posix(),
        purpose=purpose,
    )
