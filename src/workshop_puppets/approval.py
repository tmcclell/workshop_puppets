import base64
import hashlib
import json
import os
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4

from workshop_puppets import __version__
from workshop_puppets.errors import WorkshopError
from workshop_puppets.jsonio import (
    read_json,
    read_json_lines,
    sha256_file,
    write_json_atomic,
)
from workshop_puppets.locking import (
    exclusive_file_lease,
    recover_incomplete_jsonl_tail,
)
from workshop_puppets.validation import validate_document, validate_json_file


@dataclass(frozen=True)
class VerifiedApproval:
    request_id: str
    envelope_sha256: str
    max_attempts: int


def canonical_approval(envelope: dict[str, Any]) -> bytes:
    signed = {
        "schema_version": envelope["schema_version"],
        "approval": envelope["approval"],
    }
    return json.dumps(
        signed,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")


def approval_template(
    *,
    repository: str,
    project_id: str,
    beat_id: str,
    signer_id: str,
    inputs: list[dict[str, str]],
    expires_minutes: int,
    action: str = "run-fixture",
    state_namespace: str,
    state_root_digest_sha256: str,
    audit_root_digest_sha256: str,
    revocation_path_digest_sha256: str,
    trust_store_path_digest_sha256: str,
    trust_store_digest_sha256: str,
    openssh_path_digest_sha256: str,
    openssh_digest_sha256: str,
    now: datetime | None = None,
) -> dict[str, Any]:
    if action not in {"run-fixture", "reuse-fixture"}:
        raise WorkshopError(
            f"Unsupported approval action: {action}",
            code="invalid_approval",
        )
    if not 1 <= expires_minutes <= 24 * 60:
        raise WorkshopError(
            "Approval lifetime must be between 1 minute and 24 hours.",
            code="invalid_approval",
        )
    issued = now or datetime.now(UTC)
    expires = issued + timedelta(minutes=expires_minutes)
    return {
        "schema_version": "1.0",
        "approval": {
            "request_id": str(uuid4()),
            "signer_id": signer_id,
            "decision": "allow",
            "action": action,
            "pipeline_version": __version__,
            "scope": {
                "repository": repository,
                "project_id": project_id,
                "beat_id": beat_id,
                "risk_tier": "T1",
                "write_scope": ["runner-state"],
            },
            "inputs": sorted(inputs, key=lambda item: item["path"]),
            "state_namespace": state_namespace,
            "state_root_digest_sha256": state_root_digest_sha256,
            "audit_root_digest_sha256": audit_root_digest_sha256,
            "revocation_path_digest_sha256": revocation_path_digest_sha256,
            "trust_store_path_digest_sha256": trust_store_path_digest_sha256,
            "trust_store_digest_sha256": trust_store_digest_sha256,
            "openssh_path_digest_sha256": openssh_path_digest_sha256,
            "openssh_digest_sha256": openssh_digest_sha256,
            "issued_at": issued.isoformat(timespec="seconds").replace(
                "+00:00",
                "Z",
            ),
            "expires_at": expires.isoformat(timespec="seconds").replace(
                "+00:00",
                "Z",
            ),
            "max_attempts": 2,
        },
    }


def sign_approval_template(
    unsigned: dict[str, Any],
    private_key_path: Path,
    openssh_path: Path,
) -> dict[str, Any]:
    if (
        set(unsigned) != {"schema_version", "approval"}
        or unsigned.get("schema_version") != "1.0"
        or not isinstance(unsigned.get("approval"), dict)
    ):
        raise WorkshopError(
            "Unsigned approval template has an invalid object shape.",
            code="invalid_approval",
        )
    if not openssh_path.is_file():
        raise WorkshopError(
            "The configured ssh-keygen binary is unavailable.",
            code="missing_signing_tool",
        )
    envelope = {
        "schema_version": unsigned["schema_version"],
        "approval": unsigned["approval"],
    }
    with tempfile.TemporaryDirectory(prefix="workshop-approval-sign-") as temp_dir:
        message_path = Path(temp_dir) / "approval.json"
        signature_path = message_path.with_name("approval.json.sig")
        message_path.write_bytes(canonical_approval(envelope))
        process = subprocess.run(
            [
                str(openssh_path),
                "-Y",
                "sign",
                "-f",
                str(private_key_path),
                "-n",
                "workshop-puppets-approval",
                str(message_path),
            ],
            capture_output=True,
            input=b"",
            check=False,
        )
        if process.returncode != 0 or not signature_path.exists():
            raise WorkshopError(
                "ssh-keygen could not sign the approval template.",
                code="approval_signing_failed",
            )
        signature = base64.b64encode(signature_path.read_bytes()).decode("ascii")
    envelope["signature"] = {
        "algorithm": "SSH-Ed25519",
        "value": signature,
    }
    return envelope


def _parse_timestamp(value: str, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise WorkshopError(
            f"Approval {field} is not an ISO 8601 timestamp.",
            code="invalid_approval",
            details={"field": field, "value": value},
        ) from exc
    if parsed.tzinfo is None:
        raise WorkshopError(
            f"Approval {field} must include a time zone.",
            code="invalid_approval",
            details={"field": field, "value": value},
        )
    return parsed.astimezone(UTC)


def _load_revoked_request_ids(root: Path, path: Path | None) -> set[str]:
    if path is None:
        return set()
    value = validate_json_file(root, path, "revocations.schema.json")
    return set(value["request_ids"])


def _load_public_key(
    trust_store: dict[str, Any],
    signer_id: str,
) -> str:
    matches = [signer for signer in trust_store["signers"] if signer["id"] == signer_id]
    if len(matches) != 1:
        raise WorkshopError(
            f"Approval signer {signer_id!r} is not uniquely trusted.",
            code="unknown_signer",
            details={"signer_id": signer_id},
        )
    signer = matches[0]
    if signer["status"] != "active":
        raise WorkshopError(
            f"Approval signer {signer_id!r} is revoked.",
            code="revoked_signer",
            details={"signer_id": signer_id},
        )
    return signer["public_key_openssh"]


def _check_signature(
    envelope: dict[str, Any],
    public_key: str,
    openssh_path: Path,
) -> None:
    if not openssh_path.is_file():
        raise WorkshopError(
            "The configured ssh-keygen binary is unavailable.",
            code="missing_signing_tool",
        )
    try:
        signature = base64.b64decode(
            envelope["signature"]["value"],
            validate=True,
        )
    except ValueError as exc:
        raise WorkshopError(
            "Approval signature is invalid or the envelope was tampered with.",
            code="invalid_signature",
        ) from exc
    signer_id = envelope["approval"]["signer_id"]
    with tempfile.TemporaryDirectory(prefix="workshop-approval-") as temp_dir:
        temp = Path(temp_dir)
        allowed_signers = temp / "allowed_signers"
        signature_path = temp / "approval.sig"
        allowed_signers.write_text(
            f"{signer_id} {public_key}\n",
            encoding="utf-8",
        )
        signature_path.write_bytes(signature)
        process = subprocess.run(
            [
                str(openssh_path),
                "-Y",
                "verify",
                "-f",
                str(allowed_signers),
                "-I",
                signer_id,
                "-n",
                "workshop-puppets-approval",
                "-s",
                str(signature_path),
            ],
            input=canonical_approval(envelope),
            capture_output=True,
            check=False,
        )
    if process.returncode != 0:
        raise WorkshopError(
            "Approval signature is invalid or the envelope was tampered with.",
            code="invalid_signature",
        )


def _read_consumption_journal_locked(
    journal_path: Path,
    *,
    recover_tail: bool = False,
) -> list[dict[str, Any]]:
    if recover_tail:
        recover_incomplete_jsonl_tail(journal_path)
    records = read_json_lines(journal_path) if journal_path.exists() else []
    for record in records:
        if set(record) != {
            "request_id",
            "envelope_sha256",
            "run_id",
            "consumed_at",
        }:
            raise WorkshopError(
                "Approval consumption journal contains an invalid record.",
                code="audit_journal_invalid",
            )
    return records


def _consumption_marker_path(receipts_dir: Path, request_id: str) -> Path:
    return receipts_dir / f".{request_id}.consumption-transaction.json"


def _recover_consumption_transactions_locked(receipts_dir: Path) -> None:
    journal_path = receipts_dir.parent / "consumption-journal.jsonl"
    marker_paths = sorted(
        path
        for path in receipts_dir.glob(".*.consumption-transaction.json")
        if path.is_file() and not path.is_symlink()
    )
    records = _read_consumption_journal_locked(
        journal_path,
        recover_tail=bool(marker_paths),
    )
    if not marker_paths:
        return
    for marker_path in marker_paths:
        _finish_consumption_transaction_locked(
            receipts_dir,
            journal_path,
            records,
            marker_path,
        )


def _finish_consumption_transaction_locked(
    receipts_dir: Path,
    journal_path: Path,
    records: list[dict[str, Any]],
    marker_path: Path,
) -> None:
    marker = read_json(marker_path)
    if (
        set(marker) != {"schema_version", "receipt"}
        or marker["schema_version"] != "1.0"
    ):
        raise WorkshopError(
            "Approval consumption recovery marker is invalid.",
            code="approval_consumption_failed",
        )
    value = marker["receipt"]
    if not isinstance(value, dict) or set(value) != {
        "request_id",
        "envelope_sha256",
        "run_id",
        "consumed_at",
    }:
        raise WorkshopError(
            "Approval consumption recovery marker is invalid.",
            code="approval_consumption_failed",
        )
    request_id = value["request_id"]
    if not isinstance(request_id, str) or marker_path != _consumption_marker_path(
        receipts_dir, request_id
    ):
        raise WorkshopError(
            "Approval consumption recovery marker does not match its request.",
            code="approval_consumption_failed",
        )
    receipt_path = receipts_dir / f"{request_id}.json"
    committed = value in records
    if committed:
        write_json_atomic(receipt_path, value)
        if journal_path.exists():
            with journal_path.open("r+b") as stream:
                os.fsync(stream.fileno())
    else:
        receipt_path.unlink(missing_ok=True)
    marker_path.unlink()


def _check_replay_locked(
    receipts_dir: Path,
    *,
    request_id: str,
    envelope_sha256: str,
    run_id: str,
    resume: bool,
) -> None:
    receipt_path = receipts_dir / f"{request_id}.json"
    journal_path = receipts_dir.parent / "consumption-journal.jsonl"
    journal_matches = [
        record
        for record in _read_consumption_journal_locked(journal_path)
        if record["request_id"] == request_id
    ]
    if journal_matches:
        exact = any(
            record["envelope_sha256"] == envelope_sha256 and record["run_id"] == run_id
            for record in journal_matches
        )
        if resume and exact:
            if not receipt_path.exists():
                raise WorkshopError(
                    f"Approval receipt is missing for run {run_id}.",
                    code="approval_receipt_missing",
                )
        else:
            raise WorkshopError(
                f"Approval request {request_id} has already been consumed.",
                code="replayed_approval",
                details={"request_id": request_id},
            )
    if not receipt_path.exists():
        if resume:
            raise WorkshopError(
                f"Approval receipt is missing for run {run_id}.",
                code="approval_receipt_missing",
                details={"request_id": request_id, "run_id": run_id},
            )
        return
    receipt = read_json(receipt_path)
    same_run = (
        receipt.get("request_id") == request_id
        and receipt.get("envelope_sha256") == envelope_sha256
        and receipt.get("run_id") == run_id
    )
    if resume and same_run:
        return
    raise WorkshopError(
        f"Approval request {request_id} has already been consumed.",
        code="replayed_approval",
        details={"request_id": request_id},
    )


def _check_replay(
    receipts_dir: Path,
    *,
    request_id: str,
    envelope_sha256: str,
    run_id: str,
    resume: bool,
) -> None:
    journal_path = receipts_dir.parent / "consumption-journal.jsonl"
    lock_path = journal_path.with_name(f".{journal_path.name}.lock")
    with exclusive_file_lease(lock_path):
        _recover_consumption_transactions_locked(receipts_dir)
        _check_replay_locked(
            receipts_dir,
            request_id=request_id,
            envelope_sha256=envelope_sha256,
            run_id=run_id,
            resume=resume,
        )


def _reserve_receipt(
    receipts_dir: Path,
    *,
    request_id: str,
    envelope_sha256: str,
    run_id: str,
    consumed_at: str,
    allow_existing: bool,
) -> None:
    receipts_dir.mkdir(parents=True, exist_ok=True)
    receipt_path = receipts_dir / f"{request_id}.json"
    value = {
        "request_id": request_id,
        "envelope_sha256": envelope_sha256,
        "run_id": run_id,
        "consumed_at": consumed_at,
    }
    encoded = (
        json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n"
    ).encode("utf-8")
    journal_path = receipts_dir.parent / "consumption-journal.jsonl"
    journal_line = (json.dumps(value, sort_keys=True, allow_nan=False) + "\n").encode(
        "utf-8"
    )
    lock_path = journal_path.with_name(f".{journal_path.name}.lock")
    marker_path = _consumption_marker_path(receipts_dir, request_id)
    descriptor: int | None = None
    journal_committed = False
    marker_started = False
    with exclusive_file_lease(lock_path):
        try:
            _recover_consumption_transactions_locked(receipts_dir)
            if allow_existing:
                records = _read_consumption_journal_locked(journal_path)
                existing_journal = any(
                    record["request_id"] == request_id for record in records
                )
                if existing_journal or receipt_path.exists():
                    _check_replay_locked(
                        receipts_dir,
                        request_id=request_id,
                        envelope_sha256=envelope_sha256,
                        run_id=run_id,
                        resume=True,
                    )
                    return
            else:
                _check_replay_locked(
                    receipts_dir,
                    request_id=request_id,
                    envelope_sha256=envelope_sha256,
                    run_id=run_id,
                    resume=False,
                )
            write_json_atomic(
                marker_path,
                {"schema_version": "1.0", "receipt": value},
            )
            marker_started = True
            try:
                try:
                    with receipt_path.open("xb") as stream:
                        stream.write(encoded)
                        stream.flush()
                        os.fsync(stream.fileno())
                except FileExistsError as exc:
                    raise WorkshopError(
                        f"Approval request {request_id} has already been consumed.",
                        code="replayed_approval",
                        details={"request_id": request_id},
                    ) from exc
                descriptor = os.open(
                    journal_path,
                    os.O_APPEND | os.O_CREAT | os.O_WRONLY,
                    0o600,
                )
                written = os.write(descriptor, journal_line)
                if written != len(journal_line):
                    raise OSError("Approval consumption journal append was incomplete.")
                os.fsync(descriptor)
                journal_committed = True
                marker_path.unlink()
            finally:
                if descriptor is not None:
                    os.close(descriptor)
                    descriptor = None
        finally:
            if marker_started and not journal_committed:
                _recover_consumption_transactions_locked(receipts_dir)


def verify_approval(
    root: Path,
    approval_path: Path,
    trust_store_path: Path,
    *,
    repository: str,
    project_id: str,
    beat_id: str,
    action: str,
    expected_inputs: list[dict[str, str]],
    expected_write_scope: list[str],
    run_id: str,
    receipts_dir: Path,
    revocations_path: Path | None = None,
    expected_envelope_sha256: str | None = None,
    resume: bool = False,
    now: datetime | None = None,
    consume: bool = True,
    check_replay: bool = True,
    state_namespace: str,
    state_root: Path,
    audit_root: Path,
    openssh_path: Path,
) -> VerifiedApproval:
    if consume and not check_replay:
        raise WorkshopError(
            "Consuming an approval requires replay validation.",
            code="invalid_approval",
        )
    envelope = validate_json_file(root, approval_path, "approval.schema.json")
    trust_store = validate_json_file(
        root,
        trust_store_path,
        "trust-store.schema.json",
    )
    payload = envelope["approval"]
    if trust_store["owner"] != payload["signer_id"]:
        raise WorkshopError(
            "Trust store owner does not match the approval signer.",
            code="wrong_approval_owner",
            details={
                "trust_store_owner": trust_store["owner"],
                "signer_id": payload["signer_id"],
            },
        )
    if payload["state_namespace"] != state_namespace:
        raise WorkshopError(
            "Approval state namespace does not match the configured namespace.",
            code="wrong_approval_scope",
        )
    canonical_state_root = str(state_root.resolve()).encode("utf-8")
    expected_state_digest = hashlib.sha256(canonical_state_root).hexdigest()
    if payload["state_root_digest_sha256"] != expected_state_digest:
        raise WorkshopError(
            "Approval state root does not match the configured state directory.",
            code="wrong_approval_scope",
        )
    canonical_audit_root = str(audit_root.resolve()).encode("utf-8")
    expected_audit_digest = hashlib.sha256(canonical_audit_root).hexdigest()
    if payload["audit_root_digest_sha256"] != expected_audit_digest:
        raise WorkshopError(
            "Approval audit root does not match the configured audit directory.",
            code="wrong_approval_scope",
        )
    if payload["trust_store_digest_sha256"] != sha256_file(trust_store_path):
        raise WorkshopError(
            "Pinned owner trust store changed after approval.",
            code="changed_trust_store",
        )
    canonical_trust_path = str(trust_store_path.resolve()).encode("utf-8")
    expected_trust_path_digest = hashlib.sha256(canonical_trust_path).hexdigest()
    if payload["trust_store_path_digest_sha256"] != expected_trust_path_digest:
        raise WorkshopError(
            "Approval trust-store path does not match the configured source.",
            code="wrong_approval_scope",
        )
    canonical_openssh_path = str(openssh_path.resolve()).encode("utf-8")
    expected_openssh_path_digest = hashlib.sha256(canonical_openssh_path).hexdigest()
    if payload["openssh_path_digest_sha256"] != expected_openssh_path_digest:
        raise WorkshopError(
            "Approval OpenSSH path does not match the configured binary.",
            code="wrong_approval_scope",
        )
    if payload["openssh_digest_sha256"] != sha256_file(openssh_path):
        raise WorkshopError(
            "Configured OpenSSH binary changed after approval.",
            code="changed_openssh_binary",
        )
    if revocations_path is None:
        raise WorkshopError(
            "An authenticated revocation snapshot is required.",
            code="revocation_source_required",
        )
    canonical_revocations = str(revocations_path.resolve()).encode("utf-8")
    expected_revocation_digest = hashlib.sha256(canonical_revocations).hexdigest()
    if payload["revocation_path_digest_sha256"] != expected_revocation_digest:
        raise WorkshopError(
            "Approval revocation path does not match the configured source.",
            code="wrong_approval_scope",
        )
    current_time = now or datetime.now(UTC)
    issued_at = _parse_timestamp(payload["issued_at"], "issued_at")
    expires_at = _parse_timestamp(payload["expires_at"], "expires_at")
    if issued_at > current_time + timedelta(minutes=5):
        raise WorkshopError(
            "Approval was issued in the future.",
            code="stale_approval",
        )
    if expires_at <= current_time:
        raise WorkshopError(
            "Approval has expired.",
            code="expired_approval",
            details={"expires_at": payload["expires_at"]},
        )
    if expires_at <= issued_at:
        raise WorkshopError(
            "Approval expiry must be after issue time.",
            code="invalid_approval",
        )
    if expires_at - issued_at > timedelta(hours=24):
        raise WorkshopError(
            "Fixture-run approvals may not exceed 24 hours.",
            code="invalid_approval",
        )
    if payload["action"] != action:
        raise WorkshopError(
            "Approval action does not match the requested action.",
            code="wrong_approval_scope",
            details={
                "expected": action,
                "actual": payload["action"],
            },
        )
    if payload["pipeline_version"] != __version__:
        raise WorkshopError(
            "Approval was issued for a different pipeline version.",
            code="stale_approval_version",
            details={
                "expected": __version__,
                "actual": payload["pipeline_version"],
            },
        )
    expected_scope = {
        "repository": repository,
        "project_id": project_id,
        "beat_id": beat_id,
        "risk_tier": "T1",
        "write_scope": sorted(expected_write_scope),
    }
    actual_scope = {
        **payload["scope"],
        "write_scope": sorted(payload["scope"]["write_scope"]),
    }
    if actual_scope != expected_scope:
        raise WorkshopError(
            "Approval scope does not match the requested run.",
            code="wrong_approval_scope",
            details={"expected": expected_scope, "actual": actual_scope},
        )
    expected_by_path = {item["path"]: item["sha256"] for item in expected_inputs}
    approved_by_path = {item["path"]: item["sha256"] for item in payload["inputs"]}
    if len(expected_by_path) != len(expected_inputs) or len(approved_by_path) != len(
        payload["inputs"]
    ):
        raise WorkshopError(
            "Approval inputs contain duplicate paths.",
            code="invalid_approval",
        )
    if approved_by_path != expected_by_path:
        changed = sorted(
            path
            for path in set(approved_by_path) | set(expected_by_path)
            if approved_by_path.get(path) != expected_by_path.get(path)
        )
        raise WorkshopError(
            "Approval inputs do not match the current versioned inputs.",
            code="stale_approval_inputs",
            details={"changed_inputs": changed},
        )
    public_key = _load_public_key(trust_store, payload["signer_id"])
    _check_signature(envelope, public_key, openssh_path)
    if payload["request_id"] in _load_revoked_request_ids(root, revocations_path):
        raise WorkshopError(
            "Approval request has been revoked.",
            code="revoked_approval",
            details={"request_id": payload["request_id"]},
        )
    envelope_digest = sha256_file(approval_path)
    if (
        expected_envelope_sha256 is not None
        and envelope_digest != expected_envelope_sha256
    ):
        raise WorkshopError(
            "Approval changed after its run intent was recorded.",
            code="stale_approval",
            details={
                "expected_envelope_sha256": expected_envelope_sha256,
                "actual_envelope_sha256": envelope_digest,
            },
        )
    if consume:
        _reserve_receipt(
            receipts_dir,
            request_id=payload["request_id"],
            envelope_sha256=envelope_digest,
            run_id=run_id,
            consumed_at=current_time.isoformat().replace("+00:00", "Z"),
            allow_existing=resume,
        )
    elif check_replay:
        _check_replay(
            receipts_dir,
            request_id=payload["request_id"],
            envelope_sha256=envelope_digest,
            run_id=run_id,
            resume=resume,
        )
    return VerifiedApproval(
        request_id=payload["request_id"],
        envelope_sha256=envelope_digest,
        max_attempts=payload["max_attempts"],
    )


def validate_signed_document(
    root: Path,
    envelope: dict[str, Any],
    schema_name: str = "approval.schema.json",
) -> None:
    validate_document(root, envelope, schema_name, source="approval envelope")
