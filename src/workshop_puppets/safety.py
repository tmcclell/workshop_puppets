import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from workshop_puppets.errors import WorkshopError

_SENSITIVE_KEY = re.compile(
    r"(^|_)(access_token|api_key|credential|password|private_key|secret)($|_)",
    re.IGNORECASE,
)
_SENSITIVE_VALUE = re.compile(
    r"(?i)(github_pat_[A-Za-z0-9_]{20,}|gh[pousr]_[A-Za-z0-9_]{20,}"
    r"|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----)",
)
_LOCAL_PATH = re.compile(
    r"(?i)(?<![A-Za-z0-9])(?:[A-Z]:[\\/]|file://|"
    r"\\\\[^\\/\s]+[\\/][^\\/\s]+)"
)
_POSIX_LOCAL_PATH = re.compile(
    r"(?<![A-Za-z0-9])/"
    r"(?:home|Users|root|srv|tmp|opt|mnt|media|workspace|workspaces|"
    r"github/workspace|__w|"
    r"var(?:/(?:tmp|run|folders|log|lib|local))?|"
    r"private(?:/(?:var(?:/(?:tmp|folders|run))?|tmp))?|"
    r"etc|usr(?:/local)?)"
    r"(?:/|\b)"
)
_HOME_VARIABLE = re.compile(
    r"(?i)(?:^|(?<=[\s'\"=(:]))"
    r"(?:~|\$HOME|\$\{HOME\}|\$USERPROFILE|\$\{USERPROFILE\}|%USERPROFILE%)"
    r"[\\/]"
)
_WEB_URL = re.compile(r"(?i)https?://[^\s]+")


def inspect_public_document(value: Any, *, source: str) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []

    def visit(item: Any, location: tuple[str, ...]) -> None:
        if isinstance(item, dict):
            for key, nested in item.items():
                key_path = (*location, str(key))
                if _SENSITIVE_KEY.search(str(key)):
                    findings.append(
                        {
                            "path": "/" + "/".join(key_path),
                            "kind": "sensitive-key",
                        }
                    )
                visit(nested, key_path)
            return
        if isinstance(item, list):
            for index, nested in enumerate(item):
                visit(nested, (*location, str(index)))
            return
        if isinstance(item, str):
            path = "/" + "/".join(location)
            if _SENSITIVE_VALUE.search(item):
                findings.append({"path": path, "kind": "credential-pattern"})
            non_url_text = _WEB_URL.sub("", item)
            if _LOCAL_PATH.search(item) or (
                _POSIX_LOCAL_PATH.search(non_url_text)
                or _HOME_VARIABLE.search(non_url_text)
            ):
                findings.append({"path": path, "kind": "local-path"})

    visit(value, ())
    for finding in findings:
        finding["source"] = source
    return findings


def require_public_safe(
    documents: Iterable[tuple[str, Any]],
) -> None:
    findings = [
        finding
        for source, value in documents
        for finding in inspect_public_document(value, source=source)
    ]
    if findings:
        raise WorkshopError(
            "A public document contains sensitive or machine-local data.",
            code="public_safety_failed",
            details={"findings": findings},
        )


def require_no_symlink(path: Path) -> None:
    if path.is_symlink():
        raise WorkshopError(
            f"Symbolic links are not allowed for public inputs: {path}",
            code="unsafe_path",
            details={"path": str(path)},
        )
