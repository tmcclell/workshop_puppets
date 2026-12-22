import json
import shutil
import subprocess
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from workshop_puppets.approval import (
    approval_template,
    sign_approval_template,
)
from workshop_puppets.jsonio import write_json_atomic
from workshop_puppets.repository import ProjectBeat, load_project_beat

ROOT = Path(__file__).resolve().parents[1]
PROJECT_PATH = ROOT / "projects" / "purrmission-to-proceed" / "project.json"
OPENSSH_PATH = Path(shutil.which("ssh-keygen") or "").resolve()
if not OPENSSH_PATH.is_file():
    raise RuntimeError("ssh-keygen is required for the test suite")


@dataclass(frozen=True)
class ApprovalFiles:
    envelope: Path
    trust_store: Path
    revocations: Path
    openssh: Path


def copy_repository_fixture(destination: Path) -> Path:
    for directory in ("schemas", "projects", "fixtures", "src", "tools"):
        shutil.copytree(ROOT / directory, destination / directory)
    for filename in ("pyproject.toml", "uv.lock"):
        shutil.copy2(ROOT / filename, destination / filename)
    return destination


def make_approval(
    directory: Path,
    *,
    loaded: ProjectBeat,
    signer_id: str = "fixture-owner",
    issued_at: datetime | None = None,
    expires_minutes: int = 60,
    signer_status: str = "active",
    action: str = "run-fixture",
    inputs: list[dict[str, str]] | None = None,
    state_namespace: str = "fixture-namespace",
    state_root: Path,
    audit_root: Path | None = None,
    revocations: Path | None = None,
) -> ApprovalFiles:
    directory.mkdir(parents=True, exist_ok=True)
    private_key = directory / "owner-key"
    subprocess.run(
        [
            str(OPENSSH_PATH),
            "-q",
            "-t",
            "ed25519",
            "-N",
            "",
            "-f",
            str(private_key),
        ],
        check=True,
    )
    public_key = private_key.with_suffix(".pub").read_text(encoding="utf-8").strip()
    revocations_path = revocations or directory / "revocations.json"
    if not revocations_path.exists():
        write_json_atomic(revocations_path, {"request_ids": []})
    trust_path = directory / "trust.json"
    write_json_atomic(
        trust_path,
        {
            "schema_version": "1.0",
            "owner": signer_id,
            "signers": [
                {
                    "id": signer_id,
                    "public_key_openssh": public_key,
                    "status": signer_status,
                }
            ],
        },
    )
    audit_path = audit_root or state_root.parent / "audit"
    from workshop_puppets.config import path_fingerprint
    from workshop_puppets.jsonio import sha256_file

    unsigned = approval_template(
        repository=loaded.repository_id,
        project_id=loaded.project["id"],
        beat_id=loaded.beat["id"],
        signer_id=signer_id,
        inputs=inputs or loaded.approval_inputs(),
        expires_minutes=expires_minutes,
        now=issued_at,
        action=action,
        state_namespace=state_namespace,
        state_root_digest_sha256=path_fingerprint(state_root),
        audit_root_digest_sha256=path_fingerprint(audit_path),
        revocation_path_digest_sha256=path_fingerprint(revocations_path),
        trust_store_path_digest_sha256=path_fingerprint(trust_path),
        trust_store_digest_sha256=sha256_file(trust_path),
        openssh_path_digest_sha256=path_fingerprint(OPENSSH_PATH),
        openssh_digest_sha256=sha256_file(OPENSSH_PATH),
    )
    envelope = sign_approval_template(unsigned, private_key, OPENSSH_PATH)
    envelope_path = directory / "approval.json"
    write_json_atomic(envelope_path, envelope)
    return ApprovalFiles(
        envelope_path,
        trust_path,
        revocations_path,
        OPENSSH_PATH,
    )


def load_fixture(root: Path = ROOT) -> ProjectBeat:
    return load_project_beat(
        root,
        root / "projects" / "purrmission-to-proceed" / "project.json",
    )


def write_json(path: Path, value: dict) -> None:
    path.write_text(
        json.dumps(value, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def expired_time() -> datetime:
    return datetime.now(UTC) - timedelta(hours=2)
