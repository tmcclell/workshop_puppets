import importlib.util
import json
import os
import py_compile
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.support import (
    OPENSSH_PATH,
    PROJECT_PATH,
    ROOT,
    copy_repository_fixture,
    load_fixture,
    make_approval,
)
from workshop_puppets.cli import _parser
from workshop_puppets.config import load_operator_config
from workshop_puppets.errors import WorkshopError
from workshop_puppets.repository import (
    STAGE_ORDER,
    load_project_beat,
    validate_evidence_maps,
    validate_handoffs,
    validate_repository,
)
from workshop_puppets.runner import Runner
from workshop_puppets.safety import inspect_public_document
from workshop_puppets.validation import validate_document


class RepositoryTests(unittest.TestCase):
    def test_repository_records_are_valid(self) -> None:
        records = validate_repository(ROOT)

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].beat["id"], "PTP-01")
        self.assertEqual(len(validate_handoffs(ROOT)), 1)
        evidence = validate_evidence_maps(ROOT)
        self.assertEqual(len(evidence), 1)
        self.assertEqual(len(evidence[0]["objectives"]), 19)

    def test_accepted_domain_requires_mapped_accepted_objectives(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = copy_repository_fixture(Path(directory) / "repository")
            evidence_path = (
                root
                / "projects"
                / "purrmission-to-proceed"
                / "gh-600-evidence.json"
            )
            evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
            domain = next(item for item in evidence["domains"] if item["id"] == "D1")
            domain["status"] = "accepted"
            domain["owner_decision_id"] = "owner-decision-test"
            evidence_path.write_text(json.dumps(evidence), encoding="utf-8")

            with self.assertRaises(WorkshopError) as error:
                validate_evidence_maps(root)

            self.assertEqual(error.exception.code, "semantic_validation_failed")

    def test_accepted_domain_requires_at_least_one_mapped_objective(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = copy_repository_fixture(Path(directory) / "repository")
            evidence_path = (
                root
                / "projects"
                / "purrmission-to-proceed"
                / "gh-600-evidence.json"
            )
            evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
            domain = next(item for item in evidence["domains"] if item["id"] == "D1")
            domain["status"] = "accepted"
            domain["owner_decision_id"] = "owner-decision-test"
            evidence["objectives"] = [
                item for item in evidence["objectives"] if item["domain_id"] != "D1"
            ]
            evidence_path.write_text(json.dumps(evidence), encoding="utf-8")

            with self.assertRaises(WorkshopError) as error:
                validate_evidence_maps(root)

            self.assertEqual(error.exception.code, "semantic_validation_failed")

    def test_provenance_input_is_schema_validated(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = copy_repository_fixture(Path(directory) / "repository")
            project_path = (
                root / "projects" / "purrmission-to-proceed" / "project.json"
            )
            beat_path = (
                root / "projects" / "purrmission-to-proceed" / "beats" / "PTP-01.json"
            )
            provenance_path = root / "fixtures" / "ptp-01" / "provenance.json"
            provenance_path.write_text("{}", encoding="utf-8")
            beat = json.loads(beat_path.read_text(encoding="utf-8"))
            from workshop_puppets.jsonio import sha256_file

            beat["inputs"].append(
                {
                    "id": "test-provenance",
                    "kind": "provenance",
                    "path": provenance_path.relative_to(root).as_posix(),
                    "sha256": sha256_file(provenance_path),
                }
            )
            beat_path.write_text(json.dumps(beat), encoding="utf-8")

            with self.assertRaises(WorkshopError) as error:
                load_project_beat(root, project_path)

            self.assertEqual(error.exception.code, "schema_validation_failed")

    def test_plan_is_read_only_and_bounded(self) -> None:
        before = set(Path(ROOT / "generated").glob("**/*"))
        plan = Runner(ROOT).plan(PROJECT_PATH)
        after = set(Path(ROOT / "generated").glob("**/*"))

        self.assertEqual(plan["stages"], list(STAGE_ORDER))
        self.assertEqual(
            plan["required_approval"]["write_scope"],
            ["runner-state"],
        )
        self.assertEqual(before, after)

    @unittest.skipUnless(os.name == "nt", "Windows path-alias regression")
    def test_project_path_accepts_windows_short_name_alias(self) -> None:
        import ctypes

        with tempfile.TemporaryDirectory() as directory:
            root = copy_repository_fixture(Path(directory) / "repository")
            buffer = ctypes.create_unicode_buffer(32768)
            length = ctypes.windll.kernel32.GetShortPathNameW(
                str(root.resolve()),
                buffer,
                len(buffer),
            )
            if length == 0:
                self.skipTest("Windows did not provide a short path for the fixture.")
            short_root = Path(buffer.value)
            project_path = (
                short_root / "projects" / "purrmission-to-proceed" / "project.json"
            )

            loaded = load_project_beat(root.resolve(), project_path)

            self.assertEqual(loaded.beat["id"], "PTP-01")

    def test_project_path_rejects_symlink_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = copy_repository_fixture(base / "repository")
            alias = base / "repository-alias"
            try:
                alias.symlink_to(root, target_is_directory=True)
            except OSError as exc:
                self.skipTest(f"Directory symlinks are unavailable: {exc}")
            project_path = (
                alias / "projects" / "purrmission-to-proceed" / "project.json"
            )

            with self.assertRaises(WorkshopError) as error:
                load_project_beat(root, project_path)

            self.assertEqual(error.exception.code, "unsafe_path")

    def test_public_safety_flags_credentials_and_local_paths(self) -> None:
        findings = inspect_public_document(
            {
                "access_token": "ghp_123456789012345678901234567890123456",
                "path": r"C:\private\production",
                "share": r"\\builder-07\workshop\private.json",
            },
            source="test",
        )

        self.assertEqual(
            {finding["kind"] for finding in findings},
            {"sensitive-key", "credential-pattern", "local-path"},
        )
        posix = inspect_public_document(
            {
                "home": "/home/alice/private/release.json",
                "mac": "/Users/alice/Library/Application Support/output.mov",
                "srv": "/srv/owner/workshop/clip.mp4",
                "run": "/var/run/user/1000/key",
                "tilde": "~/private/key.json",
                "home_env": "$HOME/private/key",
                "workspace": "/workspace/alice/private.txt",
                "workspaces": "/workspaces/alice/repo",
                "github_workspace": "/github/workspace/repo/private.json",
                "actions_workspace": "/__w/owner/repo/private.json",
                "combined": (
                    "See https://docs.github.com/en/actions then /srv/owner/key"
                ),
                "malformed": "http://[",
                "url": "https://docs.github.com/en/actions",
            },
            source="test",
        )
        self.assertEqual(
            [item["path"] for item in posix],
            [
                "/home",
                "/mac",
                "/srv",
                "/run",
                "/tilde",
                "/home_env",
                "/workspace",
                "/workspaces",
                "/github_workspace",
                "/actions_workspace",
                "/combined",
            ],
        )

    def test_repository_validation_rejects_runner_local_paths(self) -> None:
        local_paths = (
            r"\\builder-07\workshop\private.json",
            "/github/workspace/repo/private.json",
            "/__w/owner/repo/private.json",
        )
        for local_path in local_paths:
            with (
                self.subTest(local_path=local_path),
                tempfile.TemporaryDirectory() as directory,
            ):
                root = copy_repository_fixture(Path(directory) / "repository")
                topic_path = (
                    root
                    / "projects"
                    / "purrmission-to-proceed"
                    / "topic-map-ptp-01.json"
                )
                topic_map = json.loads(topic_path.read_text(encoding="utf-8"))
                topic_map["review"]["notes"].append(local_path)
                topic_path.write_text(
                    json.dumps(topic_map, indent=2) + "\n",
                    encoding="utf-8",
                )
                beat_path = (
                    root
                    / "projects"
                    / "purrmission-to-proceed"
                    / "beats"
                    / "PTP-01.json"
                )
                beat = json.loads(beat_path.read_text(encoding="utf-8"))
                topic_input = next(
                    item for item in beat["inputs"] if item["kind"] == "topic-map"
                )
                from workshop_puppets.jsonio import sha256_file

                topic_input["sha256"] = sha256_file(topic_path)
                beat_path.write_text(
                    json.dumps(beat, indent=2) + "\n",
                    encoding="utf-8",
                )

                with self.assertRaises(WorkshopError) as error:
                    validate_repository(root)
                self.assertEqual(error.exception.code, "public_safety_failed")

    def test_repository_validation_checks_topic_source_references(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = copy_repository_fixture(Path(directory) / "repository")
            topic_path = (
                root / "projects" / "purrmission-to-proceed" / "topic-map-ptp-01.json"
            )
            topic_map = json.loads(topic_path.read_text(encoding="utf-8"))
            topic_map["topics"][0]["source_ids"].append("missing-source-id")
            topic_path.write_text(
                json.dumps(topic_map, indent=2) + "\n",
                encoding="utf-8",
            )
            beat_path = (
                root / "projects" / "purrmission-to-proceed" / "beats" / "PTP-01.json"
            )
            beat = json.loads(beat_path.read_text(encoding="utf-8"))
            topic_input = next(
                item for item in beat["inputs"] if item["kind"] == "topic-map"
            )
            from workshop_puppets.jsonio import sha256_file

            topic_input["sha256"] = sha256_file(topic_path)
            beat_path.write_text(
                json.dumps(beat, indent=2) + "\n",
                encoding="utf-8",
            )

            with self.assertRaises(WorkshopError) as error:
                validate_repository(root)
            self.assertEqual(error.exception.code, "missing_source")

    def test_failed_workflow_fixture_is_rejected(self) -> None:
        from workshop_puppets.jsonio import sha256_file
        from workshop_puppets.validation import validate_json_file

        with tempfile.TemporaryDirectory() as directory:
            root = copy_repository_fixture(Path(directory) / "repository")
            project_path = root / "projects" / "purrmission-to-proceed" / "project.json"
            beat_path = (
                root / "projects" / "purrmission-to-proceed" / "beats" / "PTP-01.json"
            )
            fixture_path = root / "fixtures" / "ptp-01" / "release-trace.json"
            fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
            fixture["workflow_run"]["conclusion"] = "failure"
            fixture_path.write_text(
                json.dumps(fixture, indent=2) + "\n",
                encoding="utf-8",
            )
            beat = json.loads(beat_path.read_text(encoding="utf-8"))
            beat_input = next(
                item for item in beat["inputs"] if item["kind"] == "fixture"
            )
            beat_input["sha256"] = sha256_file(fixture_path)
            beat_path.write_text(
                json.dumps(beat, indent=2) + "\n",
                encoding="utf-8",
            )

            with self.assertRaises(WorkshopError) as error:
                load_project_beat(root, project_path)
            self.assertEqual(
                error.exception.code,
                "schema_validation_failed",
            )
            with self.assertRaises(WorkshopError):
                validate_json_file(
                    root,
                    fixture_path,
                    "trace-fixture.schema.json",
                )

    def test_fallback_schema_distinguishes_boolean_const_from_integer(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = copy_repository_fixture(Path(directory) / "repository")
            fixture_path = root / "fixtures" / "ptp-01" / "release-trace.json"
            fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
            fixture["synthetic"] = 1
            fixture_path.write_text(json.dumps(fixture), encoding="utf-8")

            with self.assertRaises(WorkshopError) as error:
                validate_document(
                    root,
                    fixture,
                    "trace-fixture.schema.json",
                    source="integer-synthetic",
                )
            self.assertEqual(error.exception.code, "schema_validation_failed")

    def test_provenance_contract_remains_explicitly_unreviewed(self) -> None:
        record = {
            "schema_version": "1.0",
            "asset_id": "synthetic-test-asset",
            "asset_type": "other",
            "origin": {
                "description": "Synthetic schema test record",
                "source_reference": "generated for an offline test",
                "import_date": "2026-01-01T00:00:00Z",
                "third_party_components": [],
            },
            "rights": {
                "basis": "No media or external rights are claimed.",
                "evidence_location": "test-only",
                "expires_at": None,
            },
            "source_sha256": "0" * 64,
            "output_sha256": None,
            "permitted_uses": ["offline schema validation"],
            "restrictions": ["Not a cleared production asset."],
            "clearance": "proposed",
            "reviewer": None,
            "owner_decision_id": None,
        }

        validate_document(
            ROOT,
            record,
            "provenance-record.schema.json",
            source="test-provenance",
        )

    def test_partial_stage_list_cannot_report_fixture_completion(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = copy_repository_fixture(Path(directory) / "repository")
            beat_path = (
                root / "projects" / "purrmission-to-proceed" / "beats" / "PTP-01.json"
            )
            beat = json.loads(beat_path.read_text(encoding="utf-8"))
            beat["stages"] = ["report"]
            beat_path.write_text(json.dumps(beat), encoding="utf-8")

            with self.assertRaises(WorkshopError) as error:
                load_project_beat(
                    root,
                    root / "projects" / "purrmission-to-proceed" / "project.json",
                )
            self.assertEqual(
                error.exception.code,
                "semantic_validation_failed",
            )

    def test_owner_config_and_trust_store_are_external_to_repository(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            root = copy_repository_fixture(base / "repository")
            owner = base / "owner"
            owner.mkdir()
            loaded = load_fixture(root)
            files = make_approval(
                owner,
                loaded=loaded,
                state_root=owner / "state",
                audit_root=owner / "audit",
            )
            config_path = owner / "operator.json"
            config_path.write_text(
                json.dumps(
                    {
                        "schema_version": "1.0",
                        "state_namespace": "owner-test",
                        "state_root": "state",
                        "revocations_path": files.revocations.name,
                        "trust_store_path": files.trust_store.name,
                        "audit_root": "audit",
                        "openssh_path": str(OPENSSH_PATH),
                    }
                ),
                encoding="utf-8",
            )

            config = load_operator_config(root, config_path)
            self.assertEqual(
                config["trust_store_path_value"],
                files.trust_store.resolve(),
            )

            internal = root / "operator.json"
            internal.write_text(
                config_path.read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            with self.assertRaises(WorkshopError) as error:
                load_operator_config(root, internal)
            self.assertEqual(
                error.exception.code,
                "unsafe_operator_config",
            )

            nested = {
                **json.loads(config_path.read_text(encoding="utf-8")),
                "audit_root": "state/audit",
            }
            config_path.write_text(json.dumps(nested), encoding="utf-8")
            with self.assertRaises(WorkshopError) as overlap:
                load_operator_config(root, config_path)
            self.assertEqual(
                overlap.exception.code,
                "unsafe_operator_config",
            )

    def test_cli_does_not_accept_trust_or_operator_path_overrides(self) -> None:
        with self.assertRaises(SystemExit):
            _parser().parse_args(
                [
                    "run",
                    "--approval",
                    "approval.json",
                    "--trust-store",
                    "trust.json",
                ]
            )
        with self.assertRaises(SystemExit):
            _parser().parse_args(
                [
                    "--operator-config",
                    "operator.json",
                    "plan",
                ]
            )
        with self.assertRaises(SystemExit):
            _parser().parse_args(
                [
                    "--root",
                    "other-checkout",
                    "plan",
                ]
            )

    def test_operator_launcher_ignores_planted_source_cache(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = copy_repository_fixture(Path(directory) / "repository")
            cli_path = root / "src" / "workshop_puppets" / "cli.py"
            original = cli_path.read_bytes()
            original_stat = cli_path.stat()
            planted = b'raise RuntimeError("planted cache executed")\n'
            planted += b"#" + b" " * (len(original) - len(planted) - 2) + b"\n"
            cli_path.write_bytes(planted)
            os.utime(
                cli_path,
                ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns),
            )
            cache_path = Path(importlib.util.cache_from_source(str(cli_path)))
            py_compile.compile(
                str(cli_path),
                cfile=str(cache_path),
                dfile=str(cli_path),
                invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP,
                doraise=True,
            )
            cli_path.write_bytes(original)
            os.utime(
                cli_path,
                ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns),
            )

            result = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-S",
                    str(root / "tools" / "workshop_puppets.py"),
                    "plan",
                ],
                cwd=root,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("planted cache executed", result.stderr)
            self.assertIn('"mode": "read-only-plan"', result.stdout)

            unisolated = subprocess.run(
                [
                    sys.executable,
                    str(root / "tools" / "workshop_puppets.py"),
                    "plan",
                ],
                cwd=root,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(unisolated.returncode, 0)
            self.assertIn("python -I -S", unisolated.stderr)

    def test_operator_launcher_refuses_native_or_tools_shadow_modules(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = copy_repository_fixture(Path(directory) / "repository")
            tools_shadow = root / "tools" / "tempfile.py"
            tools_shadow.write_text(
                'raise RuntimeError("tools tempfile shadow executed")\n',
                encoding="utf-8",
            )
            native_shadow = (
                root
                / "src"
                / "workshop_puppets"
                / ("approval.pyd" if os.name == "nt" else "approval.so")
            )
            native_shadow.write_bytes(b"not a valid extension")

            result = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-S",
                    str(root / "tools" / "workshop_puppets.py"),
                    "plan",
                ],
                cwd=root,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("shadow executed", result.stderr)
            self.assertIn('"mode": "read-only-plan"', result.stdout)

    def test_operator_launcher_refuses_unbound_subpackages(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = copy_repository_fixture(Path(directory) / "repository")
            nested_package = root / "src" / "workshop_puppets" / "cli"
            nested_package.mkdir()
            (nested_package / "__init__.py").write_text(
                'raise RuntimeError("unbound subpackage executed")\n',
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-S",
                    str(root / "tools" / "workshop_puppets.py"),
                    "plan",
                ],
                cwd=root,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertNotIn("unbound subpackage executed", result.stderr)


if __name__ == "__main__":
    unittest.main()
