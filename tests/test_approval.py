import json
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock
from uuid import uuid4

from tests.support import expired_time, load_fixture, make_approval
from workshop_puppets.approval import verify_approval
from workshop_puppets.errors import WorkshopError


class SimulatedTermination(BaseException):
    pass


class ApprovalTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.loaded = load_fixture()
        self.state = self.directory / "state"
        self.audit = self.directory / "audit"
        self.files = make_approval(
            self.directory,
            loaded=self.loaded,
            state_root=self.state,
            audit_root=self.audit,
        )
        self.common = {
            "root": self.loaded.root,
            "approval_path": self.files.envelope,
            "trust_store_path": self.files.trust_store,
            "repository": self.loaded.repository_id,
            "project_id": self.loaded.project["id"],
            "beat_id": self.loaded.beat["id"],
            "action": "run-fixture",
            "expected_inputs": self.loaded.approval_inputs(),
            "expected_write_scope": ["runner-state"],
            "run_id": str(uuid4()),
            "receipts_dir": self.audit / "approvals",
            "revocations_path": self.files.revocations,
            "state_namespace": "fixture-namespace",
            "state_root": self.state,
            "audit_root": self.audit,
            "openssh_path": self.files.openssh,
        }

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_valid_approval_is_consumed_once(self) -> None:
        verified = verify_approval(**self.common)

        self.assertTrue(verified.request_id)
        with self.assertRaises(WorkshopError) as error:
            verify_approval(**{**self.common, "run_id": str(uuid4())})
        self.assertEqual(error.exception.code, "replayed_approval")

    def test_deleted_receipt_does_not_reset_replay_state(self) -> None:
        verified = verify_approval(**self.common)
        receipt = self.audit / "approvals" / f"{verified.request_id}.json"
        receipt.unlink()

        with self.assertRaises(WorkshopError) as error:
            verify_approval(**{**self.common, "run_id": str(uuid4())})
        self.assertEqual(error.exception.code, "replayed_approval")

    def test_concurrent_consumption_has_one_winner(self) -> None:
        barrier = threading.Barrier(2)

        def consume(run_id: str):
            barrier.wait()
            return verify_approval(
                **{
                    **self.common,
                    "run_id": run_id,
                }
            )

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(consume, str(uuid4())),
                executor.submit(consume, str(uuid4())),
            ]
            results = []
            errors = []
            for future in futures:
                try:
                    results.append(future.result())
                except WorkshopError as error:
                    errors.append(error)

        self.assertEqual(len(results), 1)
        self.assertEqual([error.code for error in errors], ["replayed_approval"])

    def test_short_consumption_write_is_rolled_back_for_retry(self) -> None:
        real_write = os.write

        def short_consumption_write(descriptor, data):
            if b'"consumed_at"' in data:
                return real_write(descriptor, data[: len(data) // 3])
            return real_write(descriptor, data)

        with (
            mock.patch(
                "workshop_puppets.approval.os.write",
                side_effect=short_consumption_write,
            ),
            self.assertRaises(OSError),
        ):
            verify_approval(**self.common)

        envelope = json.loads(self.files.envelope.read_text(encoding="utf-8"))
        receipt = (
            self.audit / "approvals" / f"{envelope['approval']['request_id']}.json"
        )
        journal = self.audit / "consumption-journal.jsonl"
        self.assertFalse(receipt.exists())
        self.assertEqual(journal.read_text(encoding="utf-8"), "")

        verified = verify_approval(**self.common)
        self.assertEqual(
            verified.request_id,
            envelope["approval"]["request_id"],
        )
        self.assertTrue(receipt.is_file())

    def test_interrupted_consumption_recovers_after_process_exit(self) -> None:
        real_write = os.write
        import workshop_puppets.approval as approval

        real_recover = approval._recover_consumption_transactions_locked
        recovery_calls = 0

        def interrupt_after_partial_write(descriptor, data):
            if b'"consumed_at"' in data:
                real_write(descriptor, data[: len(data) // 3])
                raise SimulatedTermination
            return real_write(descriptor, data)

        def skip_inflight_cleanup(receipts_dir):
            nonlocal recovery_calls
            recovery_calls += 1
            if recovery_calls == 1:
                return real_recover(receipts_dir)
            return None

        with (
            mock.patch(
                "workshop_puppets.approval.os.write",
                side_effect=interrupt_after_partial_write,
            ),
            mock.patch(
                "workshop_puppets.approval._recover_consumption_transactions_locked",
                side_effect=skip_inflight_cleanup,
            ),
            self.assertRaises(SimulatedTermination),
        ):
            verify_approval(**self.common)

        self.assertTrue(
            any(self.audit.glob("approvals/.*.consumption-transaction.json"))
        )
        verified = verify_approval(**self.common)
        envelope = json.loads(self.files.envelope.read_text(encoding="utf-8"))
        self.assertEqual(verified.request_id, envelope["approval"]["request_id"])
        self.assertFalse(
            any(self.audit.glob("approvals/.*.consumption-transaction.json"))
        )

    def test_approval_cannot_switch_state_or_revocation_location(self) -> None:
        with self.assertRaises(WorkshopError) as alternate_state:
            verify_approval(
                **{
                    **self.common,
                    "state_root": self.directory / "alternate-state",
                    "audit_root": self.audit,
                    "receipts_dir": self.directory / "alternate-state" / "approvals",
                }
            )
        self.assertEqual(
            alternate_state.exception.code,
            "wrong_approval_scope",
        )

        with self.assertRaises(WorkshopError) as alternate_binary:
            copied_binary = self.directory / "ssh-keygen-copy.exe"
            copied_binary.write_bytes(self.files.openssh.read_bytes())
            verify_approval(
                **{
                    **self.common,
                    "openssh_path": copied_binary,
                }
            )
        self.assertEqual(
            alternate_binary.exception.code,
            "wrong_approval_scope",
        )

        alternate_revocations = self.directory / "copied-revocations.json"
        alternate_revocations.write_text(
            self.files.revocations.read_text(encoding="utf-8"),
            encoding="utf-8",
        )
        with self.assertRaises(WorkshopError) as alternate_revocation:
            verify_approval(
                **{
                    **self.common,
                    "revocations_path": alternate_revocations,
                }
            )
        self.assertEqual(
            alternate_revocation.exception.code,
            "wrong_approval_scope",
        )

        replacement = make_approval(
            self.directory / "replacement-trust",
            loaded=self.loaded,
            state_root=self.state,
            audit_root=self.audit,
            revocations=self.files.revocations,
        )
        with self.assertRaises(WorkshopError) as alternate_trust:
            verify_approval(
                **{
                    **self.common,
                    "trust_store_path": replacement.trust_store,
                }
            )
        self.assertEqual(
            alternate_trust.exception.code,
            "changed_trust_store",
        )

        copied_trust = self.directory / "copied-trust.json"
        copied_trust.write_bytes(self.files.trust_store.read_bytes())
        with self.assertRaises(WorkshopError) as copied_trust_error:
            verify_approval(
                **{
                    **self.common,
                    "trust_store_path": copied_trust,
                }
            )
        self.assertEqual(
            copied_trust_error.exception.code,
            "wrong_approval_scope",
        )

    def test_tampered_approval_is_rejected(self) -> None:
        envelope = json.loads(self.files.envelope.read_text(encoding="utf-8"))
        envelope["approval"]["max_attempts"] = 3
        tampered = self.directory / "tampered.json"
        tampered.write_text(json.dumps(envelope), encoding="utf-8")

        with self.assertRaises(WorkshopError) as error:
            verify_approval(**{**self.common, "approval_path": tampered})
        self.assertEqual(error.exception.code, "invalid_signature")

    def test_stale_input_is_rejected(self) -> None:
        changed = [{**item} for item in self.common["expected_inputs"]]
        changed[0]["sha256"] = "0" * 64

        with self.assertRaises(WorkshopError) as error:
            verify_approval(**{**self.common, "expected_inputs": changed})
        self.assertEqual(error.exception.code, "stale_approval_inputs")

    def test_missing_and_wrong_scope_approvals_are_rejected(self) -> None:
        with self.assertRaises(WorkshopError) as missing:
            verify_approval(
                **{
                    **self.common,
                    "approval_path": self.directory / "missing.json",
                }
            )
        self.assertEqual(missing.exception.code, "file_not_found")

        with self.assertRaises(WorkshopError) as wrong_scope:
            verify_approval(
                **{
                    **self.common,
                    "action": "upload-production",
                }
            )
        self.assertEqual(
            wrong_scope.exception.code,
            "wrong_approval_scope",
        )

    def test_trust_store_owner_mismatch_is_rejected(self) -> None:
        trust_store = json.loads(self.files.trust_store.read_text(encoding="utf-8"))
        trust_store["owner"] = "different-owner"
        self.files.trust_store.write_text(
            json.dumps(trust_store),
            encoding="utf-8",
        )

        with self.assertRaises(WorkshopError) as error:
            verify_approval(**self.common)
        self.assertEqual(error.exception.code, "wrong_approval_owner")

    def test_expired_approval_is_rejected(self) -> None:
        expired = make_approval(
            self.directory / "expired",
            loaded=self.loaded,
            issued_at=expired_time(),
            expires_minutes=60,
            state_root=self.state,
            audit_root=self.audit,
            revocations=self.files.revocations,
        )

        with self.assertRaises(WorkshopError) as error:
            verify_approval(
                **{
                    **self.common,
                    "approval_path": expired.envelope,
                    "trust_store_path": expired.trust_store,
                    "revocations_path": expired.revocations,
                }
            )
        self.assertEqual(error.exception.code, "expired_approval")

    def test_revoked_request_is_rejected(self) -> None:
        envelope = json.loads(self.files.envelope.read_text(encoding="utf-8"))
        self.files.revocations.write_text(
            json.dumps({"request_ids": [envelope["approval"]["request_id"]]}),
            encoding="utf-8",
        )

        with self.assertRaises(WorkshopError) as error:
            verify_approval(**self.common)
        self.assertEqual(error.exception.code, "revoked_approval")

    def test_revoked_signer_is_rejected(self) -> None:
        revoked = make_approval(
            self.directory / "revoked",
            loaded=self.loaded,
            signer_status="revoked",
            state_root=self.state,
            audit_root=self.audit,
            revocations=self.files.revocations,
        )

        with self.assertRaises(WorkshopError) as error:
            verify_approval(
                **{
                    **self.common,
                    "approval_path": revoked.envelope,
                    "trust_store_path": revoked.trust_store,
                    "revocations_path": revoked.revocations,
                }
            )
        self.assertEqual(error.exception.code, "revoked_signer")


if __name__ == "__main__":
    unittest.main()
