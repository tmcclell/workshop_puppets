import json
import os
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from tests.support import copy_repository_fixture, load_fixture, make_approval
from workshop_puppets.errors import WorkshopError
from workshop_puppets.runner import Runner


class SimulatedTermination(BaseException):
    pass


class RunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.root = copy_repository_fixture(self.directory / "repository")
        self.loaded = load_fixture(self.root)
        self.state = self.directory / "state"
        self.audit = self.directory / "audit"
        self.files = make_approval(
            self.directory / "approval",
            loaded=self.loaded,
            state_root=self.state,
            audit_root=self.audit,
        )
        self.project = self.root / "projects/purrmission-to-proceed/project.json"
        self.runner = Runner(self.root, openssh_path=self.files.openssh)
        self.state_namespace = "fixture-namespace"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_failure_resumes_without_repeating_completed_stages(self) -> None:
        failed = self.runner.start(
            self.project,
            beat_id="PTP-01",
            approval_path=self.files.envelope,
            trust_store_path=self.files.trust_store,
            state_dir=self.state,
            audit_dir=self.audit,
            revocations_path=self.files.revocations,
            simulate_failure="trace",
            state_namespace=self.state_namespace,
        )
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(
            failed["events"][-1]["error_code"],
            "trace_evidence_missing",
        )
        lock_file = self.state / failed["run_id"] / ".resume.lock"
        lock_file.write_bytes(b"\0dead-pid\n")

        completed = self.runner.resume(
            self.project,
            beat_id="PTP-01",
            approval_path=self.files.envelope,
            trust_store_path=self.files.trust_store,
            state_dir=self.state,
            audit_dir=self.audit,
            revocations_path=self.files.revocations,
            run_id=failed["run_id"],
            state_namespace=self.state_namespace,
        )

        self.assertEqual(completed["status"], "completed")
        attempts = {
            stage: [event for event in completed["events"] if event["stage"] == stage]
            for stage in ("validate", "prepare", "trace")
        }
        self.assertEqual(len(attempts["validate"]), 1)
        self.assertEqual(len(attempts["prepare"]), 1)
        self.assertEqual(len(attempts["trace"]), 2)
        package_path = self.state / completed["run_id"] / "outputs" / "package.json"
        package = json.loads(package_path.read_text(encoding="utf-8"))
        self.assertEqual(package["package_type"], "fixture-evidence-only")
        self.assertIsNone(package["clip_path"])
        self.assertTrue(
            (
                self.state
                / completed["run_id"]
                / "outputs"
                / "fixture-package"
                / "captions.vtt"
            ).is_file()
        )
        usage_path = self.state / completed["run_id"] / "outputs" / "usage.jsonl"
        usage = [
            json.loads(line)
            for line in usage_path.read_text(encoding="utf-8").splitlines()
            if line
        ]
        self.assertEqual(len(usage), 7)
        report_records = [record for record in usage if record["stage"] == "report"]
        self.assertEqual(len(report_records), 1)
        self.assertEqual(report_records[0]["outcome"], "completed")
        summary = json.loads(
            (self.state / completed["run_id"] / "outputs" / "summary.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(summary["completed_events"], 6)

    def test_missing_resume_does_not_create_owner_state(self) -> None:
        run_id = "f1f79e35-9a5e-4e77-8ae1-3c9d258aa9f8"

        with self.assertRaises(WorkshopError) as error:
            self.runner.resume(
                self.project,
                beat_id="PTP-01",
                approval_path=self.files.envelope,
                trust_store_path=self.files.trust_store,
                state_dir=self.state,
                audit_dir=self.audit,
                revocations_path=self.files.revocations,
                run_id=run_id,
                state_namespace=self.state_namespace,
            )

        self.assertEqual(error.exception.code, "file_not_found")
        self.assertFalse((self.state / run_id).exists())

    def test_failed_initial_audit_commit_remains_resumable(self) -> None:
        real_open = os.open
        checkpoint_journal = (self.audit / "checkpoint-journal.jsonl").resolve()

        def fail_checkpoint_open(path, flags, mode=0o777, *, dir_fd=None):
            if Path(path).resolve() == checkpoint_journal:
                raise OSError("simulated checkpoint journal failure")
            return real_open(path, flags, mode, dir_fd=dir_fd)

        with (
            mock.patch(
                "workshop_puppets.runner.os.open",
                side_effect=fail_checkpoint_open,
            ),
            self.assertRaises(OSError),
        ):
            self.runner.start(
                self.project,
                beat_id="PTP-01",
                approval_path=self.files.envelope,
                trust_store_path=self.files.trust_store,
                state_dir=self.state,
                audit_dir=self.audit,
                revocations_path=self.files.revocations,
                state_namespace=self.state_namespace,
            )

        run_dirs = [path for path in self.state.iterdir() if path.is_dir()]
        self.assertEqual(len(run_dirs), 1)
        run_id = json.loads(
            (run_dirs[0] / "manifest.json").read_text(encoding="utf-8")
        )["run_id"]

        completed = self.runner.resume(
            self.project,
            beat_id="PTP-01",
            approval_path=self.files.envelope,
            trust_store_path=self.files.trust_store,
            state_dir=self.state,
            audit_dir=self.audit,
            revocations_path=self.files.revocations,
            run_id=run_id,
            state_namespace=self.state_namespace,
        )
        self.assertEqual(completed["status"], "completed")

    def test_failed_checkpoint_update_restores_the_last_audited_state(self) -> None:
        real_open = os.open
        checkpoint_journal = (self.audit / "checkpoint-journal.jsonl").resolve()
        checkpoint_opens = 0

        def fail_second_checkpoint_open(path, flags, mode=0o777, *, dir_fd=None):
            nonlocal checkpoint_opens
            if Path(path).resolve() == checkpoint_journal:
                checkpoint_opens += 1
                if checkpoint_opens == 2:
                    raise OSError("simulated checkpoint journal failure")
            return real_open(path, flags, mode, dir_fd=dir_fd)

        with (
            mock.patch(
                "workshop_puppets.runner.os.open",
                side_effect=fail_second_checkpoint_open,
            ),
            self.assertRaises(OSError),
        ):
            self.runner.start(
                self.project,
                beat_id="PTP-01",
                approval_path=self.files.envelope,
                trust_store_path=self.files.trust_store,
                state_dir=self.state,
                audit_dir=self.audit,
                revocations_path=self.files.revocations,
                state_namespace=self.state_namespace,
            )

        run_dir = next(path for path in self.state.iterdir() if path.is_dir())
        manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["events"], [])

        completed = self.runner.resume(
            self.project,
            beat_id="PTP-01",
            approval_path=self.files.envelope,
            trust_store_path=self.files.trust_store,
            state_dir=self.state,
            audit_dir=self.audit,
            revocations_path=self.files.revocations,
            run_id=manifest["run_id"],
            state_namespace=self.state_namespace,
        )
        self.assertEqual(completed["status"], "completed")

    def test_short_checkpoint_write_is_removed_before_resume(self) -> None:
        real_write = os.write
        checkpoint_writes = 0

        def short_second_checkpoint_write(descriptor, data):
            nonlocal checkpoint_writes
            if b'"manifest_sha256"' in data:
                checkpoint_writes += 1
                if checkpoint_writes == 2:
                    return real_write(descriptor, data[: len(data) // 3])
            return real_write(descriptor, data)

        with (
            mock.patch(
                "workshop_puppets.runner.os.write",
                side_effect=short_second_checkpoint_write,
            ),
            self.assertRaises(OSError),
        ):
            self.runner.start(
                self.project,
                beat_id="PTP-01",
                approval_path=self.files.envelope,
                trust_store_path=self.files.trust_store,
                state_dir=self.state,
                audit_dir=self.audit,
                revocations_path=self.files.revocations,
                state_namespace=self.state_namespace,
            )

        run_dir = next(path for path in self.state.iterdir() if path.is_dir())
        manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["events"], [])
        journal_lines = (
            (self.audit / "checkpoint-journal.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        )
        self.assertEqual(len(journal_lines), 1)
        json.loads(journal_lines[0])

        completed = self.runner.resume(
            self.project,
            beat_id="PTP-01",
            approval_path=self.files.envelope,
            trust_store_path=self.files.trust_store,
            state_dir=self.state,
            audit_dir=self.audit,
            revocations_path=self.files.revocations,
            run_id=manifest["run_id"],
            state_namespace=self.state_namespace,
        )
        self.assertEqual(completed["status"], "completed")

    def test_manifest_hash_failure_restores_the_previous_checkpoint(self) -> None:
        from workshop_puppets.runner import sha256_bytes as real_sha256_bytes

        manifest_hashes = 0

        def fail_second_manifest_hash(value):
            nonlocal manifest_hashes
            manifest_hashes += 1
            if manifest_hashes == 2:
                raise OSError("simulated manifest hash failure")
            return real_sha256_bytes(value)

        with (
            mock.patch(
                "workshop_puppets.runner.sha256_bytes",
                side_effect=fail_second_manifest_hash,
            ),
            self.assertRaises(OSError),
        ):
            self.runner.start(
                self.project,
                beat_id="PTP-01",
                approval_path=self.files.envelope,
                trust_store_path=self.files.trust_store,
                state_dir=self.state,
                audit_dir=self.audit,
                revocations_path=self.files.revocations,
                state_namespace=self.state_namespace,
            )

        run_dir = next(path for path in self.state.iterdir() if path.is_dir())
        manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["events"], [])

        completed = self.runner.resume(
            self.project,
            beat_id="PTP-01",
            approval_path=self.files.envelope,
            trust_store_path=self.files.trust_store,
            state_dir=self.state,
            audit_dir=self.audit,
            revocations_path=self.files.revocations,
            run_id=manifest["run_id"],
            state_namespace=self.state_namespace,
        )
        self.assertEqual(completed["status"], "completed")

    def test_interrupted_checkpoint_recovers_after_process_exit(self) -> None:
        real_write = os.write
        real_recover = self.runner._recover_checkpoint_transaction_locked
        recovery_calls = 0

        def interrupt_after_partial_write(descriptor, data):
            if b'"manifest_sha256"' in data:
                real_write(descriptor, data[: len(data) // 3])
                raise SimulatedTermination
            return real_write(descriptor, data)

        def skip_inflight_cleanup(run_dir, audit_dir, journal_path):
            nonlocal recovery_calls
            recovery_calls += 1
            if recovery_calls == 1:
                return real_recover(run_dir, audit_dir, journal_path)
            return None

        with (
            mock.patch(
                "workshop_puppets.runner.os.write",
                side_effect=interrupt_after_partial_write,
            ),
            mock.patch.object(
                self.runner,
                "_recover_checkpoint_transaction_locked",
                side_effect=skip_inflight_cleanup,
            ),
            self.assertRaises(SimulatedTermination),
        ):
            self.runner.start(
                self.project,
                beat_id="PTP-01",
                approval_path=self.files.envelope,
                trust_store_path=self.files.trust_store,
                state_dir=self.state,
                audit_dir=self.audit,
                revocations_path=self.files.revocations,
                state_namespace=self.state_namespace,
            )

        run_dir = next(path for path in self.state.iterdir() if path.is_dir())
        self.assertTrue((run_dir / ".checkpoint-transaction.json").is_file())
        interrupted = json.loads(
            (run_dir / "manifest.json").read_text(encoding="utf-8")
        )
        completed = self.runner.resume(
            self.project,
            beat_id="PTP-01",
            approval_path=self.files.envelope,
            trust_store_path=self.files.trust_store,
            state_dir=self.state,
            audit_dir=self.audit,
            revocations_path=self.files.revocations,
            run_id=interrupted["run_id"],
            state_namespace=self.state_namespace,
        )
        self.assertEqual(completed["status"], "completed")
        self.assertFalse((run_dir / ".checkpoint-transaction.json").exists())

    def test_consumed_pending_start_is_recoverable_before_checkpoint(self) -> None:
        real_verify = __import__(
            "workshop_puppets.runner",
            fromlist=["verify_approval"],
        ).verify_approval
        verification_calls = 0

        def terminate_after_consumption(*args, **kwargs):
            nonlocal verification_calls
            verified = real_verify(*args, **kwargs)
            verification_calls += 1
            if verification_calls == 2:
                raise SimulatedTermination
            return verified

        with (
            mock.patch(
                "workshop_puppets.runner.verify_approval",
                side_effect=terminate_after_consumption,
            ),
            self.assertRaises(SimulatedTermination),
        ):
            self.runner.start(
                self.project,
                beat_id="PTP-01",
                approval_path=self.files.envelope,
                trust_store_path=self.files.trust_store,
                state_dir=self.state,
                audit_dir=self.audit,
                revocations_path=self.files.revocations,
                state_namespace=self.state_namespace,
            )

        run_dir = next(path for path in self.state.iterdir() if path.is_dir())
        self.assertTrue((run_dir / ".pending-start.json").is_file())
        self.assertFalse((run_dir / "manifest.json").exists())
        run_id = run_dir.name

        completed = self.runner.resume(
            self.project,
            beat_id="PTP-01",
            approval_path=self.files.envelope,
            trust_store_path=self.files.trust_store,
            state_dir=self.state,
            audit_dir=self.audit,
            revocations_path=self.files.revocations,
            run_id=run_id,
            state_namespace=self.state_namespace,
        )
        self.assertEqual(completed["status"], "completed")
        self.assertFalse((run_dir / ".pending-start.json").exists())

    def test_pending_intent_mismatch_does_not_consume_approval(self) -> None:
        real_verify = __import__(
            "workshop_puppets.runner",
            fromlist=["verify_approval"],
        ).verify_approval
        verification_calls = 0

        def terminate_before_consumption(*args, **kwargs):
            nonlocal verification_calls
            verification_calls += 1
            if verification_calls == 2:
                raise SimulatedTermination
            return real_verify(*args, **kwargs)

        with (
            mock.patch(
                "workshop_puppets.runner.verify_approval",
                side_effect=terminate_before_consumption,
            ),
            self.assertRaises(SimulatedTermination),
        ):
            self.runner.start(
                self.project,
                beat_id="PTP-01",
                approval_path=self.files.envelope,
                trust_store_path=self.files.trust_store,
                state_dir=self.state,
                audit_dir=self.audit,
                revocations_path=self.files.revocations,
                state_namespace=self.state_namespace,
            )

        run_dir = next(path for path in self.state.iterdir() if path.is_dir())
        marker_path = run_dir / ".pending-start.json"
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
        original_attempts = marker["manifest"]["config"]["max_attempts"]
        marker["manifest"]["config"]["max_attempts"] = 3
        marker_path.write_text(
            json.dumps(marker, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        envelope = json.loads(self.files.envelope.read_text(encoding="utf-8"))
        receipt_path = (
            self.audit / "approvals" / f"{envelope['approval']['request_id']}.json"
        )

        with self.assertRaises(WorkshopError) as error:
            self.runner.resume(
                self.project,
                beat_id="PTP-01",
                approval_path=self.files.envelope,
                trust_store_path=self.files.trust_store,
                state_dir=self.state,
                audit_dir=self.audit,
                revocations_path=self.files.revocations,
                run_id=run_dir.name,
                state_namespace=self.state_namespace,
            )
        self.assertEqual(error.exception.code, "conflicting_checkpoint")
        self.assertFalse(receipt_path.exists())

        marker["manifest"]["config"]["max_attempts"] = original_attempts
        marker_path.write_text(
            json.dumps(marker, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        completed = self.runner.resume(
            self.project,
            beat_id="PTP-01",
            approval_path=self.files.envelope,
            trust_store_path=self.files.trust_store,
            state_dir=self.state,
            audit_dir=self.audit,
            revocations_path=self.files.revocations,
            run_id=run_dir.name,
            state_namespace=self.state_namespace,
        )
        self.assertEqual(completed["status"], "completed")

    def test_completed_outputs_are_reused_in_a_new_approved_run(self) -> None:
        completed = self.runner.start(
            self.project,
            beat_id="PTP-01",
            approval_path=self.files.envelope,
            trust_store_path=self.files.trust_store,
            state_dir=self.state,
            audit_dir=self.audit,
            revocations_path=self.files.revocations,
            state_namespace=self.state_namespace,
        )
        reuse_context = self.runner.approval_inputs(
            self.project,
            beat_id="PTP-01",
            state_dir=self.state,
            audit_dir=self.audit,
            reuse_from_run_id=completed["run_id"],
        )
        reuse_approval = make_approval(
            self.directory / "reuse-approval",
            loaded=self.loaded,
            action="reuse-fixture",
            inputs=reuse_context["inputs"],
            state_root=self.state,
            audit_root=self.audit,
            revocations=self.files.revocations,
        )

        reused = self.runner.start(
            self.project,
            beat_id="PTP-01",
            approval_path=reuse_approval.envelope,
            trust_store_path=reuse_approval.trust_store,
            state_dir=self.state,
            audit_dir=self.audit,
            revocations_path=reuse_approval.revocations,
            state_namespace=self.state_namespace,
            reuse_from_run_id=completed["run_id"],
        )

        self.assertEqual(reused["status"], "completed")
        reused_stages = {
            event["stage"]
            for event in reused["events"]
            if event["execution_mode"] == "reused"
        }
        self.assertEqual(
            reused_stages,
            {"validate", "prepare", "trace", "package", "verify"},
        )
        self.assertEqual(
            [
                event["execution_mode"]
                for event in reused["events"]
                if event["stage"] == "report"
            ],
            ["executed"],
        )
        source_hashes = {
            event["stage"]: event["output_sha256"]
            for event in completed["events"]
            if event["status"] == "completed" and event["stage"] != "report"
        }
        reused_hashes = {
            event["stage"]: event["output_sha256"]
            for event in reused["events"]
            if event["execution_mode"] == "reused"
        }
        self.assertEqual(reused_hashes, source_hashes)

    def test_changed_input_invalidates_resume(self) -> None:
        failed = self.runner.start(
            self.project,
            beat_id="PTP-01",
            approval_path=self.files.envelope,
            trust_store_path=self.files.trust_store,
            state_dir=self.state,
            audit_dir=self.audit,
            revocations_path=self.files.revocations,
            simulate_failure="trace",
            state_namespace=self.state_namespace,
        )
        fixture = self.root / "fixtures/ptp-01/release-trace.json"
        fixture.write_text(
            fixture.read_text(encoding="utf-8").replace(
                '"synthetic": true',
                '"synthetic": false',
            ),
            encoding="utf-8",
        )

        with self.assertRaises(WorkshopError) as error:
            self.runner.resume(
                self.project,
                beat_id="PTP-01",
                approval_path=self.files.envelope,
                trust_store_path=self.files.trust_store,
                state_dir=self.state,
                audit_dir=self.audit,
                revocations_path=self.files.revocations,
                run_id=failed["run_id"],
                state_namespace=self.state_namespace,
            )
        self.assertEqual(error.exception.code, "stale_input")

    def test_tampered_retry_limit_and_deleted_output_are_rejected(self) -> None:
        failed = self.runner.start(
            self.project,
            beat_id="PTP-01",
            approval_path=self.files.envelope,
            trust_store_path=self.files.trust_store,
            state_dir=self.state,
            audit_dir=self.audit,
            revocations_path=self.files.revocations,
            simulate_failure="trace",
            state_namespace=self.state_namespace,
        )
        run_dir = self.state / failed["run_id"]
        manifest_path = run_dir / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        manifest["config"]["max_attempts"] = 3
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

        with self.assertRaises(WorkshopError) as tampered:
            self.runner.resume(
                self.project,
                beat_id="PTP-01",
                approval_path=self.files.envelope,
                trust_store_path=self.files.trust_store,
                state_dir=self.state,
                audit_dir=self.audit,
                revocations_path=self.files.revocations,
                run_id=failed["run_id"],
                state_namespace=self.state_namespace,
            )
        self.assertEqual(
            tampered.exception.code,
            "conflicting_checkpoint",
        )

        restored = json.dumps(failed, indent=2, sort_keys=True) + "\n"
        manifest_path.write_text(
            restored,
            encoding="utf-8",
            newline="\n",
        )
        (run_dir / "outputs" / "validation.json").unlink()
        with self.assertRaises(WorkshopError) as missing:
            self.runner.resume(
                self.project,
                beat_id="PTP-01",
                approval_path=self.files.envelope,
                trust_store_path=self.files.trust_store,
                state_dir=self.state,
                audit_dir=self.audit,
                revocations_path=self.files.revocations,
                run_id=failed["run_id"],
                state_namespace=self.state_namespace,
            )
        self.assertEqual(
            missing.exception.code,
            "checkpoint_output_missing",
        )

    def test_checkpoint_journal_detects_receipt_and_output_rewrite(self) -> None:
        failed = self.runner.start(
            self.project,
            beat_id="PTP-01",
            approval_path=self.files.envelope,
            trust_store_path=self.files.trust_store,
            state_dir=self.state,
            audit_dir=self.audit,
            revocations_path=self.files.revocations,
            simulate_failure="trace",
            state_namespace=self.state_namespace,
        )
        run_dir = self.state / failed["run_id"]
        manifest_path = run_dir / "manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        validation_path = run_dir / "outputs" / "validation.json"
        validation_path.write_text(
            json.dumps(
                {
                    **json.loads(validation_path.read_text(encoding="utf-8")),
                    "forged": True,
                }
            ),
            encoding="utf-8",
        )
        validation_event = next(
            event for event in manifest["events"] if event["stage"] == "validate"
        )
        new_hash = (
            __import__("hashlib").sha256(validation_path.read_bytes()).hexdigest()
        )
        validation_event["output_sha256"] = new_hash
        validation_event["output_artifacts"][0]["sha256"] = new_hash
        manifest["output_hashes"]["validate"] = new_hash
        manifest_path.write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        receipt_path = (
            self.audit / "approvals" / f"{failed['approval']['request_id']}.json"
        )
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        receipt["manifest_sha256"] = (
            __import__("hashlib").sha256(manifest_path.read_bytes()).hexdigest()
        )
        receipt_path.write_text(
            json.dumps(receipt, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

        with self.assertRaises(WorkshopError) as error:
            self.runner.resume(
                self.project,
                beat_id="PTP-01",
                approval_path=self.files.envelope,
                trust_store_path=self.files.trust_store,
                state_dir=self.state,
                audit_dir=self.audit,
                revocations_path=self.files.revocations,
                run_id=failed["run_id"],
                state_namespace=self.state_namespace,
            )
        self.assertEqual(
            error.exception.code,
            "checkpoint_integrity_failed",
        )

    def test_io_failure_is_persisted_as_a_bounded_attempt(self) -> None:
        original = self.runner.handlers["prepare"]

        def fail_prepare(*_args):
            raise OSError("simulated disk full")

        self.runner.handlers["prepare"] = fail_prepare
        failed = self.runner.start(
            self.project,
            beat_id="PTP-01",
            approval_path=self.files.envelope,
            trust_store_path=self.files.trust_store,
            state_dir=self.state,
            audit_dir=self.audit,
            revocations_path=self.files.revocations,
            state_namespace=self.state_namespace,
        )
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(
            failed["events"][-1]["error_code"],
            "stage_io_failure",
        )

        self.runner.handlers["prepare"] = original
        completed = self.runner.resume(
            self.project,
            beat_id="PTP-01",
            approval_path=self.files.envelope,
            trust_store_path=self.files.trust_store,
            state_dir=self.state,
            audit_dir=self.audit,
            revocations_path=self.files.revocations,
            run_id=failed["run_id"],
            state_namespace=self.state_namespace,
        )
        self.assertEqual(completed["status"], "completed")
        self.assertEqual(
            len(
                [event for event in completed["events"] if event["stage"] == "prepare"]
            ),
            2,
        )

    def test_missing_caption_invalidates_resume_and_reuse(self) -> None:
        completed = self.runner.start(
            self.project,
            beat_id="PTP-01",
            approval_path=self.files.envelope,
            trust_store_path=self.files.trust_store,
            state_dir=self.state,
            audit_dir=self.audit,
            revocations_path=self.files.revocations,
            state_namespace=self.state_namespace,
        )
        captions = (
            self.state
            / completed["run_id"]
            / "outputs"
            / "fixture-package"
            / "captions.vtt"
        )
        captions.unlink()

        with self.assertRaises(WorkshopError) as resume_error:
            self.runner.resume(
                self.project,
                beat_id="PTP-01",
                approval_path=self.files.envelope,
                trust_store_path=self.files.trust_store,
                state_dir=self.state,
                audit_dir=self.audit,
                revocations_path=self.files.revocations,
                run_id=completed["run_id"],
                state_namespace=self.state_namespace,
            )
        self.assertEqual(
            resume_error.exception.code,
            "checkpoint_output_missing",
        )

        with self.assertRaises(WorkshopError) as reuse_error:
            self.runner.approval_inputs(
                self.project,
                beat_id="PTP-01",
                state_dir=self.state,
                audit_dir=self.audit,
                reuse_from_run_id=completed["run_id"],
            )
        self.assertEqual(
            reuse_error.exception.code,
            "checkpoint_output_missing",
        )

    def test_concurrent_resumes_do_not_repeat_the_stage(self) -> None:
        failed = self.runner.start(
            self.project,
            beat_id="PTP-01",
            approval_path=self.files.envelope,
            trust_store_path=self.files.trust_store,
            state_dir=self.state,
            audit_dir=self.audit,
            revocations_path=self.files.revocations,
            state_namespace=self.state_namespace,
            simulate_failure="trace",
        )
        original_trace = self.runner.handlers["trace"]
        trace_entries = 0

        def delayed_trace(*args):
            nonlocal trace_entries
            trace_entries += 1
            time.sleep(0.2)
            return original_trace(*args)

        self.runner.handlers["trace"] = delayed_trace

        def resume():
            return self.runner.resume(
                self.project,
                beat_id="PTP-01",
                approval_path=self.files.envelope,
                trust_store_path=self.files.trust_store,
                state_dir=self.state,
                audit_dir=self.audit,
                revocations_path=self.files.revocations,
                run_id=failed["run_id"],
                state_namespace=self.state_namespace,
            )

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(resume), executor.submit(resume)]
            results = []
            errors = []
            for future in futures:
                try:
                    results.append(future.result())
                except WorkshopError as error:
                    errors.append(error)

        self.assertEqual(trace_entries, 1)
        self.assertTrue(all(result["status"] == "completed" for result in results))
        self.assertTrue(
            len(errors) <= 1 and all(error.code == "run_locked" for error in errors)
        )

    def test_checkpoint_journal_commits_are_serialized_across_runs(self) -> None:
        other_files = make_approval(
            self.directory / "other-approval",
            loaded=self.loaded,
            state_root=self.state,
            audit_root=self.audit,
        )
        real_write = os.write
        real_lease = Runner._checkpoint_journal_lease
        roles = threading.local()
        first_write_entered = threading.Event()
        second_write_entered = threading.Event()
        release_first_write = threading.Event()
        second_lock_attempted = threading.Event()
        write_count = 0
        write_guard = threading.Lock()

        def gated_write(descriptor, data):
            nonlocal write_count
            if b'"manifest_sha256"' in data:
                with write_guard:
                    write_count += 1
                    current_write = write_count
                if current_write == 1:
                    first_write_entered.set()
                    if not release_first_write.wait(timeout=5):
                        raise OSError("timed out waiting to release checkpoint write")
                elif current_write == 2:
                    second_write_entered.set()
            return real_write(descriptor, data)

        @contextmanager
        def observed_lease(journal_path):
            if getattr(roles, "run", None) == "second":
                second_lock_attempted.set()
            with real_lease(journal_path):
                yield

        def start(role, files):
            roles.run = role
            return self.runner.start(
                self.project,
                beat_id="PTP-01",
                approval_path=files.envelope,
                trust_store_path=files.trust_store,
                state_dir=self.state,
                audit_dir=self.audit,
                revocations_path=files.revocations,
                state_namespace=self.state_namespace,
            )

        with (
            mock.patch(
                "workshop_puppets.runner.os.write",
                side_effect=gated_write,
            ),
            mock.patch.object(
                Runner,
                "_checkpoint_journal_lease",
                new=staticmethod(observed_lease),
            ),
            ThreadPoolExecutor(max_workers=2) as executor,
        ):
            first = executor.submit(start, "first", self.files)
            self.assertTrue(first_write_entered.wait(timeout=5))
            second = executor.submit(start, "second", other_files)
            try:
                self.assertTrue(second_lock_attempted.wait(timeout=5))
                self.assertFalse(second_write_entered.is_set())
            finally:
                release_first_write.set()
            completed = [
                (first.result(), self.files),
                (second.result(), other_files),
            ]

        self.assertTrue(
            all(manifest["status"] == "completed" for manifest, _files in completed)
        )
        for manifest, files in completed:
            resumed = self.runner.resume(
                self.project,
                beat_id="PTP-01",
                approval_path=files.envelope,
                trust_store_path=files.trust_store,
                state_dir=self.state,
                audit_dir=self.audit,
                revocations_path=files.revocations,
                run_id=manifest["run_id"],
                state_namespace=self.state_namespace,
            )
            self.assertEqual(resumed["status"], "completed")

    def test_checkpoint_journal_reads_wait_for_active_rollback(self) -> None:
        completed = self.runner.start(
            self.project,
            beat_id="PTP-01",
            approval_path=self.files.envelope,
            trust_store_path=self.files.trust_store,
            state_dir=self.state,
            audit_dir=self.audit,
            revocations_path=self.files.revocations,
            state_namespace=self.state_namespace,
        )
        other_files = make_approval(
            self.directory / "reader-race-approval",
            loaded=self.loaded,
            state_root=self.state,
            audit_root=self.audit,
        )
        real_write = os.write
        real_lease = Runner._checkpoint_journal_lease
        roles = threading.local()
        partial_write_entered = threading.Event()
        release_partial_write = threading.Event()
        reader_lock_attempted = threading.Event()

        def pause_partial_checkpoint_write(descriptor, data):
            if b'"manifest_sha256"' in data:
                written = real_write(descriptor, data[: len(data) // 3])
                partial_write_entered.set()
                if not release_partial_write.wait(timeout=5):
                    raise OSError("timed out waiting to release partial write")
                return written
            return real_write(descriptor, data)

        @contextmanager
        def observed_lease(journal_path):
            if getattr(roles, "run", None) == "reader":
                reader_lock_attempted.set()
            with real_lease(journal_path):
                yield

        def start_other():
            roles.run = "writer"
            return self.runner.start(
                self.project,
                beat_id="PTP-01",
                approval_path=other_files.envelope,
                trust_store_path=other_files.trust_store,
                state_dir=self.state,
                audit_dir=self.audit,
                revocations_path=other_files.revocations,
                state_namespace=self.state_namespace,
            )

        def resume_completed():
            roles.run = "reader"
            return self.runner.resume(
                self.project,
                beat_id="PTP-01",
                approval_path=self.files.envelope,
                trust_store_path=self.files.trust_store,
                state_dir=self.state,
                audit_dir=self.audit,
                revocations_path=self.files.revocations,
                run_id=completed["run_id"],
                state_namespace=self.state_namespace,
            )

        with (
            mock.patch(
                "workshop_puppets.runner.os.write",
                side_effect=pause_partial_checkpoint_write,
            ),
            mock.patch.object(
                Runner,
                "_checkpoint_journal_lease",
                new=staticmethod(observed_lease),
            ),
            ThreadPoolExecutor(max_workers=2) as executor,
        ):
            writer = executor.submit(start_other)
            self.assertTrue(partial_write_entered.wait(timeout=5))
            reader = executor.submit(resume_completed)
            try:
                self.assertTrue(reader_lock_attempted.wait(timeout=5))
                self.assertFalse(reader.done())
            finally:
                release_partial_write.set()
            with self.assertRaises(OSError):
                writer.result()
            self.assertEqual(reader.result()["status"], "completed")

    def test_initial_run_holds_the_same_run_lease(self) -> None:
        entered_prepare = threading.Event()
        release_prepare = threading.Event()
        original_prepare = self.runner.handlers["prepare"]

        def delayed_prepare(*args):
            entered_prepare.set()
            release_prepare.wait(timeout=5)
            return original_prepare(*args)

        self.runner.handlers["prepare"] = delayed_prepare

        def start():
            return self.runner.start(
                self.project,
                beat_id="PTP-01",
                approval_path=self.files.envelope,
                trust_store_path=self.files.trust_store,
                state_dir=self.state,
                audit_dir=self.audit,
                revocations_path=self.files.revocations,
                state_namespace=self.state_namespace,
            )

        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(start)
            self.assertTrue(entered_prepare.wait(timeout=5))
            try:
                manifest_path = next(self.state.glob("*/manifest.json"))
                run_id = json.loads(manifest_path.read_text(encoding="utf-8"))["run_id"]
                with self.assertRaises(WorkshopError) as error:
                    self.runner.resume(
                        self.project,
                        beat_id="PTP-01",
                        approval_path=self.files.envelope,
                        trust_store_path=self.files.trust_store,
                        state_dir=self.state,
                        audit_dir=self.audit,
                        revocations_path=self.files.revocations,
                        run_id=run_id,
                        state_namespace=self.state_namespace,
                    )
                self.assertEqual(error.exception.code, "run_locked")
            finally:
                release_prepare.set()
            completed = future.result()

        self.assertEqual(completed["status"], "completed")

    def test_reopened_windows_lease_locks_from_first_byte(self) -> None:
        run_dir = self.state / "existing-run"
        run_dir.mkdir(parents=True)
        lease_path = run_dir / ".resume.lock"
        lease_path.write_bytes(b"\0existing-lease\n")

        class WindowsOS:
            name = "nt"

            def __getattr__(self, name):
                return getattr(os, name)

        lock_positions = []

        class WindowsLocking:
            LK_NBLCK = 1
            LK_UNLCK = 2

            @staticmethod
            def locking(fd, _mode, _count):
                lock_positions.append(os.lseek(fd, 0, os.SEEK_CUR))

        with (
            mock.patch("workshop_puppets.runner.os", WindowsOS()),
            mock.patch.dict("sys.modules", {"msvcrt": WindowsLocking}),
        ):
            with Runner._run_lease(run_dir, create=False):
                pass

        self.assertEqual(lock_positions, [0, 0])

    def test_report_finalization_failure_is_a_bounded_attempt(self) -> None:
        original_report = self.runner.handlers["report"]

        def report_then_fail(*args):
            original_report(*args)
            self.runner.handlers["report"] = original_report
            raise OSError("simulated finalization failure")

        self.runner.handlers["report"] = report_then_fail
        failed = self.runner.start(
            self.project,
            beat_id="PTP-01",
            approval_path=self.files.envelope,
            trust_store_path=self.files.trust_store,
            state_dir=self.state,
            audit_dir=self.audit,
            revocations_path=self.files.revocations,
            state_namespace=self.state_namespace,
        )
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["events"][-1]["error_code"], "stage_io_failure")
        self.assertFalse(
            (self.state / failed["run_id"] / "outputs" / "summary.json").is_file()
        )

        completed = self.runner.resume(
            self.project,
            beat_id="PTP-01",
            approval_path=self.files.envelope,
            trust_store_path=self.files.trust_store,
            state_dir=self.state,
            audit_dir=self.audit,
            revocations_path=self.files.revocations,
            run_id=failed["run_id"],
            state_namespace=self.state_namespace,
        )
        self.assertEqual(completed["status"], "completed")
        self.assertEqual(
            len([event for event in completed["events"] if event["stage"] == "report"]),
            2,
        )


if __name__ == "__main__":
    unittest.main()
