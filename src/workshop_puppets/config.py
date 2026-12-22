import hashlib
import os
from pathlib import Path

from workshop_puppets.errors import WorkshopError
from workshop_puppets.jsonio import read_json
from workshop_puppets.validation import validate_document


def owner_config_path() -> Path:
    if os.name == "nt":
        import ctypes

        buffer = ctypes.create_unicode_buffer(260)
        result = ctypes.windll.shell32.SHGetFolderPathW(
            0,
            26,
            0,
            0,
            buffer,
        )
        if result != 0:
            raise WorkshopError(
                "Windows owner profile directory could not be resolved.",
                code="owner_profile_unavailable",
            )
        return Path(buffer.value) / "workshop-puppets" / "operator.json"
    import pwd

    owner_home = Path(pwd.getpwuid(os.getuid()).pw_dir)
    return owner_home / ".config" / "workshop-puppets" / "operator.json"


def load_operator_config(root: Path, path: Path | None = None) -> dict:
    config_path = path or owner_config_path()
    resolved_root = root.resolve()
    try:
        config_path.resolve().relative_to(resolved_root)
    except ValueError:
        pass
    else:
        raise WorkshopError(
            "Owner trust configuration must be outside the repository.",
            code="unsafe_operator_config",
        )
    config = read_json(config_path)
    validate_document(
        root,
        config,
        "operator-config.schema.json",
        source=str(config_path),
    )
    state_root = Path(config["state_root"]).expanduser()
    revocations_path = Path(config["revocations_path"]).expanduser()
    trust_store_path = Path(config["trust_store_path"]).expanduser()
    audit_root = Path(config["audit_root"]).expanduser()
    openssh_path = Path(config["openssh_path"]).expanduser()
    if not openssh_path.is_absolute():
        raise WorkshopError(
            "OpenSSH path must be an absolute owner-controlled executable path.",
            code="unsafe_operator_config",
        )
    paths = (
        state_root,
        revocations_path,
        trust_store_path,
        audit_root,
    )
    if any(item.is_absolute() for item in paths):
        raise WorkshopError(
            "Owner config paths must be relative to the owner config directory.",
            code="unsafe_operator_config",
        )
    base = config_path.parent.resolve()
    config["state_root_path"] = (base / state_root).resolve()
    config["revocations_path_value"] = (base / revocations_path).resolve()
    config["trust_store_path_value"] = (base / trust_store_path).resolve()
    config["audit_root_path"] = (base / audit_root).resolve()
    config["openssh_path_value"] = openssh_path.resolve()
    for name in (
        "state_root_path",
        "revocations_path_value",
        "trust_store_path_value",
        "audit_root_path",
    ):
        try:
            config[name].relative_to(resolved_root)
        except ValueError:
            continue
        raise WorkshopError(
            f"Owner-controlled {name} must be outside the repository.",
            code="unsafe_operator_config",
        )
    try:
        config["openssh_path_value"].relative_to(resolved_root)
    except ValueError:
        pass
    else:
        raise WorkshopError(
            "OpenSSH verification binary must be outside the repository.",
            code="unsafe_operator_config",
        )
    if not config["openssh_path_value"].is_file():
        raise WorkshopError(
            f"OpenSSH binary does not exist: {config['openssh_path_value']}",
            code="owner_profile_unavailable",
        )

    def _overlaps(first: Path, second: Path) -> bool:
        try:
            first.relative_to(second)
        except ValueError:
            try:
                second.relative_to(first)
            except ValueError:
                return False
        return True

    if _overlaps(config["audit_root_path"], config["state_root_path"]):
        raise WorkshopError(
            "Audit state must not overlap mutable runner state.",
            code="unsafe_operator_config",
        )
    for protected in (
        config_path,
        config["revocations_path_value"],
        config["trust_store_path_value"],
    ):
        if _overlaps(protected.resolve(), config["state_root_path"]) or _overlaps(
            protected.resolve(),
            config["audit_root_path"],
        ):
            raise WorkshopError(
                "Owner config, trust, and revocations may not live inside "
                "mutable state or audit directories.",
                code="unsafe_operator_config",
            )
    revocations = read_json(config["revocations_path_value"])
    validate_document(
        root,
        revocations,
        "revocations.schema.json",
        source=str(config["revocations_path_value"]),
    )
    validate_document(
        root,
        read_json(config["trust_store_path_value"]),
        "trust-store.schema.json",
        source=str(config["trust_store_path_value"]),
    )
    return config


def namespace_for(config: dict) -> str:
    return config["state_namespace"]


def path_fingerprint(path: Path) -> str:
    return hashlib.sha256(str(path.resolve()).encode("utf-8")).hexdigest()
