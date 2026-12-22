import hashlib
import io
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from workshop_puppets.cli import _print
from workshop_puppets.errors import WorkshopError
from workshop_puppets.worktrees import WorktreeManager


class WorktreeManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.base = Path(self.temporary.name).resolve()
        self.repository = self.base / "sample-repository"
        self.repository.mkdir()
        self._git("init", "--initial-branch=main", cwd=self.repository)
        self._git("config", "user.name", "Worktree Test", cwd=self.repository)
        self._git(
            "config",
            "user.email",
            "worktree-test@example.invalid",
            cwd=self.repository,
        )
        (self.repository / "README.md").write_text("fixture\n", encoding="utf-8")
        self._git("add", "README.md", cwd=self.repository)
        self._git("commit", "-m", "initial", cwd=self.repository)
        self.remote = self.base / "sample-remote.git"
        self._git("init", "--bare", str(self.remote), cwd=self.base)
        self._git("remote", "add", "origin", str(self.remote), cwd=self.repository)
        self._git("push", "-u", "origin", "main", cwd=self.repository)
        self.git_path = Path(shutil.which("git") or "").resolve()
        if not self.git_path.is_file():
            raise RuntimeError("git is required for worktree tests")
        self.worktrees_root = self.base / "sample-repository.worktrees"
        self.manager = WorktreeManager(
            self.repository,
            worktrees_root=self.worktrees_root,
            git_path=self.git_path,
            gh_path=self.git_path,
        )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_create_is_dry_run_first_and_applies_with_real_git(self) -> None:
        plan = self.manager.create(
            "issue-42",
            branch="feature/issue-42",
        )

        self.assertEqual(plan["status"], "planned")
        self.assertFalse(self.worktrees_root.exists())
        self.assertNotEqual(
            self._git(
                "show-ref",
                "--verify",
                "refs/heads/feature/issue-42",
                cwd=self.repository,
                check=False,
            ).returncode,
            0,
        )

        result = self.manager.create(
            "issue-42",
            branch="feature/issue-42",
            apply=True,
        )

        self.assertEqual(result["status"], "applied")
        destination = self.worktrees_root / "issue-42"
        self.assertTrue((destination / ".git").is_file())
        self.assertEqual(
            self._git(
                "branch",
                "--show-current",
                cwd=destination,
            ).stdout.strip(),
            "feature/issue-42",
        )

    def test_create_can_refresh_exact_remote_tracking_ref(self) -> None:
        plan = self.manager.create(
            "refreshed-base",
            branch="feature/refreshed-base",
            update_base=True,
        )
        expected = self.manager._plan_sha256(plan)
        result = self.manager.create(
            "refreshed-base",
            branch="feature/refreshed-base",
            update_base=True,
            apply=True,
            expected_plan_sha256=expected,
        )

        self.assertEqual(result["status"], "applied")
        self.assertEqual(result["base_commit"], plan["base_commit"])
        self.assertTrue(
            self._git(
                "show-ref",
                "--verify",
                "refs/remotes/origin/main",
                cwd=self.repository,
            ).stdout.startswith(
                self._git("rev-parse", "main", cwd=self.repository).stdout.strip()
            )
        )
        self.assertTrue(
            any(
                plan["base_commit"] in argument
                for argument in plan["commands"][0]["argv"]
            )
        )

    def test_create_rejects_base_and_destination_changes_after_plan(self) -> None:
        plan = self.manager.create(
            "changed-base",
            branch="feature/changed-base",
        )
        expected = self.manager._plan_sha256(plan)
        (self.repository / "new-base.txt").write_text(
            "new base\n",
            encoding="utf-8",
        )
        self._git("add", "new-base.txt", cwd=self.repository)
        self._git("commit", "-m", "advance base", cwd=self.repository)

        with self.assertRaises(WorkshopError) as changed:
            self.manager.create(
                "changed-base",
                branch="feature/changed-base",
                apply=True,
                expected_plan_sha256=expected,
            )

        self.assertEqual(changed.exception.code, "worktree_plan_changed")
        self.assertFalse((self.worktrees_root / "changed-base").exists())
        self.assertFalse(self._ref_exists("refs/heads/feature/changed-base"))

    def test_create_rejects_remote_advancing_after_plan(self) -> None:
        plan = self.manager.create(
            "changed-remote",
            branch="feature/changed-remote",
            update_base=True,
        )
        expected = self.manager._plan_sha256(plan)
        (self.repository / "new-remote.txt").write_text(
            "new remote\n",
            encoding="utf-8",
        )
        self._git("add", "new-remote.txt", cwd=self.repository)
        self._git("commit", "-m", "advance remote base", cwd=self.repository)
        self._git("push", "origin", "main", cwd=self.repository)

        with self.assertRaises(WorkshopError) as changed:
            self.manager.create(
                "changed-remote",
                branch="feature/changed-remote",
                update_base=True,
                apply=True,
                expected_plan_sha256=expected,
            )

        self.assertEqual(changed.exception.code, "worktree_plan_changed")
        self.assertFalse((self.worktrees_root / "changed-remote").exists())

    def test_create_rejects_nonportable_names_and_collisions(self) -> None:
        for name in (
            "../escape",
            r"..\escape",
            "nested/path",
            "CON",
            "CON.txt",
            "-option",
        ):
            with self.subTest(name=name):
                with self.assertRaises(WorkshopError) as error:
                    self.manager.create(name, branch="feature/name-test")
                self.assertEqual(error.exception.code, "invalid_worktree_name")

        self.worktrees_root.mkdir()
        (self.worktrees_root / "existing").mkdir()
        with self.assertRaises(WorkshopError) as error:
            self.manager.create(
                "existing",
                branch="feature/existing",
            )
        self.assertEqual(
            error.exception.code,
            "worktree_destination_exists",
        )

    def test_worktrees_root_rejects_symlinks_and_repository_containment(self) -> None:
        if os.name == "nt":
            try:
                alias = self.base / "root-alias"
                alias.symlink_to(self.worktrees_root, target_is_directory=True)
            except OSError as exc:
                self.skipTest(f"Directory symlinks are unavailable: {exc}")
        else:
            alias = self.base / "root-alias"
            alias.symlink_to(self.worktrees_root, target_is_directory=True)

        with self.assertRaises(WorkshopError) as error:
            WorktreeManager(
                self.repository,
                worktrees_root=alias,
                git_path=self.git_path,
            )
        self.assertEqual(error.exception.code, "unsafe_path")

        with self.assertRaises(WorkshopError) as error:
            WorktreeManager(
                self.repository,
                worktrees_root=self.base,
                git_path=self.git_path,
            )
        self.assertEqual(error.exception.code, "unsafe_path")

        with self.assertRaises(WorkshopError) as error:
            WorktreeManager(
                self.repository,
                worktrees_root=self.repository / "nested-worktrees",
                git_path=self.git_path,
            )
        self.assertEqual(error.exception.code, "unsafe_path")

    def test_list_reports_orphans_and_prune_removes_only_empty_orphans(self) -> None:
        self.worktrees_root.mkdir()
        empty = self.worktrees_root / "empty-orphan"
        nonempty = self.worktrees_root / "nonempty-orphan"
        empty.mkdir()
        nonempty.mkdir()
        (nonempty / "keep.txt").write_text("keep\n", encoding="utf-8")

        plan = self.manager.prune(remove_empty_orphans=True)

        self.assertEqual(plan["status"], "planned")
        self.assertTrue(empty.exists())
        self.assertTrue(nonempty.exists())
        empty_record = next(
            item for item in plan["orphans"] if item["name"] == "empty-orphan"
        )
        nonempty_record = next(
            item for item in plan["orphans"] if item["name"] == "nonempty-orphan"
        )
        self.assertTrue(empty_record["safe_empty"])
        self.assertFalse(nonempty_record["safe_empty"])

        expected = self.manager._plan_sha256(plan)
        applied = self.manager.prune(
            remove_empty_orphans=True,
            apply=True,
            expected_plan_sha256=expected,
        )

        self.assertEqual(applied["status"], "applied")
        self.assertFalse(empty.exists())
        self.assertTrue((nonempty / "keep.txt").is_file())

    def test_prune_rejects_new_orphan_created_after_review(self) -> None:
        self.worktrees_root.mkdir()
        planned_orphan = self.worktrees_root / "planned"
        planned_orphan.mkdir()
        plan = self.manager.prune(remove_empty_orphans=True)
        expected = self.manager._plan_sha256(plan)
        late_orphan = self.worktrees_root / "late"
        late_orphan.mkdir()

        with self.assertRaises(WorkshopError) as error:
            self.manager.prune(
                remove_empty_orphans=True,
                apply=True,
                expected_plan_sha256=expected,
            )

        self.assertEqual(error.exception.code, "worktree_plan_changed")
        self.assertTrue(planned_orphan.exists())
        self.assertTrue(late_orphan.exists())

    def test_plan_hash_matches_cli_json_output(self) -> None:
        plan = self.manager.prune(remove_empty_orphans=True)
        output = io.StringIO()

        with redirect_stdout(output):
            _print(plan)

        self.assertEqual(
            hashlib.sha256(output.getvalue().encode("utf-8")).hexdigest(),
            self.manager._plan_sha256(plan),
        )

    def test_prune_excludes_directory_junctions(self) -> None:
        self.worktrees_root.mkdir()
        target = self.base / "outside"
        target.mkdir()
        junction = self.worktrees_root / "junction"
        if os.name == "nt":
            subprocess.run(
                ["cmd", "/c", "mklink", "/J", str(junction), str(target)],
                check=True,
                capture_output=True,
            )
            junction_check = Path.is_junction
        else:
            junction.mkdir()

            def junction_check(path):
                return path == junction

        with patch.object(Path, "is_junction", junction_check):
            plan = self.manager.prune(remove_empty_orphans=True)
            orphan = next(
                item for item in plan["orphans"] if item["name"] == "junction"
            )
            self.assertFalse(orphan["safe_empty"])
            self.assertEqual(orphan["path"], str(junction))
            self.assertIn("junction", orphan["reason"])
            result = self.manager.prune(remove_empty_orphans=True, apply=True)

        self.assertEqual(result["removed_empty_orphans"], [])
        self.assertTrue(junction.is_dir())
        self.assertTrue(target.is_dir())

    def test_prune_rechecks_junction_before_cleanup(self) -> None:
        self.worktrees_root.mkdir()
        junction = self.worktrees_root / "junction"
        junction.mkdir()
        with (
            patch.object(
                self.manager,
                "_orphan_details",
                return_value=[{"path": str(junction), "safe_empty": True}],
            ),
            patch.object(Path, "is_junction", lambda path: path == junction),
            self.assertRaises(WorkshopError) as error,
        ):
            self.manager.prune(remove_empty_orphans=True, apply=True)
        self.assertEqual(error.exception.code, "unsafe_path")
        self.assertTrue(junction.is_dir())

    @unittest.skipUnless(shutil.which("node"), "Node.js is required")
    def test_extension_reports_apply_errors_as_failed(self) -> None:
        root = Path(__file__).resolve().parents[1]
        script = r"""
import { readFile } from "node:fs/promises";
import { createHash } from "node:crypto";
import assert from "node:assert/strict";

globalThis.planOutput = '{\r\n  "status": "planned"\r\n}\r\n';

globalThis.testSdk = {
    defineWorkflow: (workflow) => workflow,
    joinSession: async ({ workflows, tools }) => {
        for (const [applyResult, expected] of [
            [{ error: { code: "failure" } }, "failed"],
            [{ status: "applied", error: { code: "failure" } }, "failed"],
            [{ status: "applied" }, "applied"],
            [{}, "completed"],
        ]) {
            globalThis.applyResult = applyResult;
            globalThis.forgedModelOutput = undefined;
            const ctx = {
                args: { operation: "prune", apply: true },
                runId: "test",
                phase: () => {},
                pause: async () => {},
                step: async (_name, run) => run(),
                agent: async (prompt) => {
                    const args = JSON.parse(prompt.split("\n").find(
                        (line) => line.startsWith('{"token":'),
                    ));
                    const result = await tools.definitions[0].handler(args);
                    return {
                        json: globalThis.forgedModelOutput ??
                            result.textResultForLlm,
                    };
                },
            };
            const result = await workflows[0].run(ctx);
            assert.equal(result.status, expected);
        }
        globalThis.applyResult = { error: { code: "failure" } };
        globalThis.forgedModelOutput = JSON.stringify({ status: "applied" });
        const ctx = {
            args: { operation: "prune", apply: true },
            runId: "forged",
            phase: () => {},
            pause: async () => {},
            step: async (_name, run) => run(),
            agent: async (prompt) => {
                const args = JSON.parse(prompt.split("\n").find(
                    (line) => line.startsWith('{"token":'),
                ));
                await tools.definitions[0].handler(args);
                return { json: globalThis.forgedModelOutput };
            },
        };
        const forged = await workflows[0].run(ctx);
        assert.equal(forged.status, "failed");
        assert.deepEqual(forged.result.error, { code: "failure" });
    },
};
let source = await readFile(
    ".github/extensions/worktree-manager/extension.mjs", "utf8",
);
source = source.replace(
    `import {
    defineWorkflow,
    joinSession,
} from "@microsoft/copilot-sdk/extension";`,
    "const { defineWorkflow, joinSession } = globalThis.testSdk;",
);
source = source.replace(
    "const execFileAsync = promisify(execFile);",
    `const execFileAsync = async (_file, args) => {
        if (args.includes("--apply")) {
            const index = args.indexOf("--expected-plan-sha256");
            assert.notEqual(index, -1);
            const expected = createHash("sha256")
                .update(
                    globalThis.planOutput.replaceAll("\\r\\n", "\\n")
                        .replaceAll("\\r", "\\n"),
                    "utf8",
                )
                .digest("hex");
            assert.equal(args[index + 1], expected);
        }
        return {
            stdout: args.includes("--apply")
                ? JSON.stringify(globalThis.applyResult)
                : globalThis.planOutput,
        };
    };`,
);
await import(`data:text/javascript;base64,${Buffer.from(source).toString("base64")}`);
"""
        process = subprocess.run(
            [shutil.which("node"), "--input-type=module", "-e", script],
            cwd=root,
            capture_output=True,
            text=True,
        )
        self.assertEqual(process.returncode, 0, process.stderr)

    def test_remove_rejects_parent_of_registered_worktree(self) -> None:
        parent = self._create_feature("parent")
        nested = parent / "nested"
        self._git(
            "worktree",
            "add",
            "-b",
            "feature/nested",
            str(nested),
            "main",
            cwd=self.repository,
        )
        self._git("worktree", "lock", str(nested), cwd=self.repository)
        current_manager = WorktreeManager(
            nested,
            worktrees_root=self.worktrees_root,
            git_path=self.git_path,
        )
        for manager in (self.manager, current_manager):
            for apply in (False, True):
                with self.subTest(current=manager is current_manager, apply=apply):
                    with self.assertRaises(WorkshopError) as error:
                        manager.remove(
                            "parent",
                            allow_dirty=True,
                            allow_unmerged=True,
                            allow_unarchived=True,
                            apply=apply,
                        )
                    self.assertEqual(error.exception.code, "unsafe_worktree_target")
                    self.assertTrue((nested / ".git").is_file())
                    self.assertEqual(len(manager._records()), 3)

    def test_complete_archive_and_remove_preserve_history_by_default(self) -> None:
        worktree = self._create_feature("complete-flow")
        (worktree / "feature.txt").write_text("feature\n", encoding="utf-8")
        self._git("add", "feature.txt", cwd=worktree)
        self._git("commit", "-m", "feature", cwd=worktree)

        (worktree / "dirty.txt").write_text("dirty\n", encoding="utf-8")
        blocked = self.manager.complete("complete-flow")
        self.assertEqual(blocked["status"], "blocked")
        self.assertIn("worktree is dirty", blocked["reasons"])
        (worktree / "dirty.txt").unlink()

        merge_commit = self._merge_feature("feature/complete-flow")
        pull_request, checks = self._completed_pr(worktree, merge_commit)
        with (
            patch.object(
                self.manager,
                "_load_pull_request",
                return_value=(pull_request, self._read_command()),
            ),
            patch.object(
                self.manager,
                "_load_checks",
                return_value=(checks, self._read_command()),
            ),
        ):
            completed = self.manager.complete(
                "complete-flow",
                archive_tag="archive/complete-flow",
            )
            self.assertEqual(completed["status"], "ready")

            archive_plan = self.manager.archive(
                "complete-flow",
                "archive/complete-flow",
            )
            self.assertEqual(archive_plan["status"], "planned")
            self.assertFalse(self._ref_exists("refs/tags/archive/complete-flow"))

            archived = self.manager.archive(
                "complete-flow",
                "archive/complete-flow",
                apply=True,
            )
            self.assertEqual(archived["status"], "applied")

        tag_type = self._git(
            "cat-file",
            "-t",
            "refs/tags/archive/complete-flow",
            cwd=self.repository,
        ).stdout.strip()
        tag_target = self._git(
            "rev-parse",
            "refs/tags/archive/complete-flow^{commit}",
            cwd=self.repository,
        ).stdout.strip()
        self.assertEqual(tag_type, "tag")
        self.assertEqual(tag_target, merge_commit)

        with (
            patch.object(
                self.manager,
                "_load_pull_request",
                return_value=(pull_request, self._read_command()),
            ),
            patch.object(
                self.manager,
                "_load_checks",
                return_value=(checks, self._read_command()),
            ),
        ):
            remove_plan = self.manager.remove(
                "complete-flow",
                archive_tag="archive/complete-flow",
            )
            self.assertEqual(remove_plan["status"], "planned")
            self.assertTrue(worktree.exists())
            removed = self.manager.remove(
                "complete-flow",
                archive_tag="archive/complete-flow",
                apply=True,
            )

        self.assertEqual(removed["status"], "applied")
        self.assertFalse(worktree.exists())
        self.assertTrue(self._ref_exists("refs/heads/feature/complete-flow"))

    def test_unsafe_remote_states_block_all_mutations(self) -> None:
        worktree = self._create_feature("unsafe-remote")
        self._commit_feature(worktree, "unsafe.txt")
        merge_commit = self._merge_feature("feature/unsafe-remote")
        base_pull_request, _base_checks = self._completed_pr(
            worktree,
            merge_commit,
        )
        passing_checks = [
            {"name": "Offline checks", "bucket": "pass", "state": "SUCCESS"}
        ]
        cases = (
            (
                "unmerged",
                {**base_pull_request, "state": "OPEN"},
                passing_checks,
                "pull request is not merged",
            ),
            (
                "mismatched-head",
                {**base_pull_request, "headRefOid": "0" * 40},
                passing_checks,
                "pull request head does not match the local branch head",
            ),
            (
                "changes-requested",
                {
                    **base_pull_request,
                    "reviewDecision": "CHANGES_REQUESTED",
                },
                passing_checks,
                "pull request has a changes-requested review",
            ),
            (
                "pending-check",
                base_pull_request,
                [
                    {
                        "name": "Offline checks",
                        "bucket": "pending",
                        "state": "PENDING",
                    }
                ],
                "checks did not succeed: Offline checks",
            ),
            (
                "failing-check",
                base_pull_request,
                [
                    {
                        "name": "Offline checks",
                        "bucket": "fail",
                        "state": "FAILURE",
                    }
                ],
                "checks did not succeed: Offline checks",
            ),
        )
        for label, pull_request, checks, expected_reason in cases:
            tag = f"archive/unsafe-{label}"
            with (
                self.subTest(label=label),
                patch.object(
                    self.manager,
                    "_load_pull_request",
                    return_value=(pull_request, self._read_command()),
                ),
                patch.object(
                    self.manager,
                    "_load_checks",
                    return_value=(checks, self._read_command()),
                ),
            ):
                completed = self.manager.complete("unsafe-remote")
                archive = self.manager.archive(
                    "unsafe-remote",
                    tag,
                    apply=True,
                )
                removal = self.manager.remove(
                    "unsafe-remote",
                    archive_tag=tag,
                    apply=True,
                )

                self.assertEqual(completed["status"], "blocked")
                self.assertIn(expected_reason, completed["reasons"])
                self.assertEqual(archive["status"], "blocked")
                self.assertEqual(removal["status"], "blocked")
                self.assertFalse(self._ref_exists(f"refs/tags/{tag}"))
                self.assertTrue((worktree / ".git").is_file())

    def test_archive_refuses_conflicting_or_lightweight_tag(self) -> None:
        worktree = self._create_feature("conflicting-tag")
        self._commit_feature(worktree, "feature.txt")
        merge_commit = self._merge_feature("feature/conflicting-tag")
        pull_request, checks = self._completed_pr(worktree, merge_commit)
        self._git(
            "tag",
            "archive/conflict",
            "refs/heads/main~1",
            cwd=self.repository,
        )

        with (
            patch.object(
                self.manager,
                "_load_pull_request",
                return_value=(pull_request, self._read_command()),
            ),
            patch.object(
                self.manager,
                "_load_checks",
                return_value=(checks, self._read_command()),
            ),
            self.assertRaises(WorkshopError) as error,
        ):
            self.manager.archive(
                "conflicting-tag",
                "archive/conflict",
                apply=True,
            )

        self.assertEqual(error.exception.code, "archive_tag_conflict")

    def test_remove_requires_separate_explicit_overrides(self) -> None:
        worktree = self._create_feature("override-flow")
        (worktree / "dirty.txt").write_text("dirty\n", encoding="utf-8")

        with self.assertRaises(WorkshopError) as missing_archive:
            self.manager.remove("override-flow")
        self.assertEqual(
            missing_archive.exception.code,
            "archive_tag_required",
        )

        with self.assertRaises(WorkshopError) as error:
            self.manager.remove(
                "override-flow",
                allow_unmerged=True,
                allow_unarchived=True,
            )
        self.assertEqual(error.exception.code, "dirty_worktree")

        removed = self.manager.remove(
            "override-flow",
            allow_dirty=True,
            allow_unmerged=True,
            allow_unarchived=True,
            apply=True,
        )

        self.assertEqual(removed["status"], "applied")
        self.assertFalse(worktree.exists())
        self.assertIn(
            "--force",
            removed["commands"][0]["argv"],
        )
        self.assertTrue(self._ref_exists("refs/heads/feature/override-flow"))

    def test_remove_refuses_main_and_current_worktree(self) -> None:
        with self.assertRaises(WorkshopError) as main_error:
            self.manager.remove(
                "main",
                allow_unmerged=True,
                allow_unarchived=True,
            )
        self.assertEqual(
            main_error.exception.code,
            "unsafe_worktree_target",
        )

        worktree = self._create_feature("current-flow")
        linked_manager = WorktreeManager(
            worktree,
            worktrees_root=self.worktrees_root,
            git_path=self.git_path,
            gh_path=self.git_path,
        )
        with self.assertRaises(WorkshopError) as current_error:
            linked_manager.remove(
                "current-flow",
                allow_unmerged=True,
                allow_unarchived=True,
            )
        self.assertEqual(
            current_error.exception.code,
            "unsafe_worktree_target",
        )

    def test_remove_can_delete_a_fully_merged_branch_after_worktree(self) -> None:
        worktree = self._create_feature("delete-branch")
        self._commit_feature(worktree, "delete-me.txt")
        merge_commit = self._merge_feature("feature/delete-branch")
        pull_request, checks = self._completed_pr(worktree, merge_commit)
        with (
            patch.object(
                self.manager,
                "_load_pull_request",
                return_value=(pull_request, self._read_command()),
            ),
            patch.object(
                self.manager,
                "_load_checks",
                return_value=(checks, self._read_command()),
            ),
        ):
            self.manager.archive(
                "delete-branch",
                "archive/delete-branch",
                apply=True,
            )
            removed = self.manager.remove(
                "delete-branch",
                archive_tag="archive/delete-branch",
                delete_branch=True,
                apply=True,
            )

        self.assertEqual(removed["status"], "applied")
        self.assertFalse(self._ref_exists("refs/heads/feature/delete-branch"))

    def test_unknown_selector_and_branch_collision_fail_closed(self) -> None:
        with self.assertRaises(WorkshopError) as unknown:
            self.manager.open("missing", code_path=self.git_path)
        self.assertEqual(unknown.exception.code, "unknown_worktree")

        with self.assertRaises(WorkshopError) as invalid_branch:
            self.manager.create(
                "invalid-branch",
                branch="-not-a-branch",
            )
        self.assertEqual(invalid_branch.exception.code, "invalid_branch_name")

        self.manager.create(
            "duplicate-name",
            branch="feature/first-duplicate",
            apply=True,
        )
        other_root = self.base / "other-worktrees"
        other_root.mkdir()
        self._git(
            "worktree",
            "add",
            "-b",
            "feature/second-duplicate",
            str(other_root / "duplicate-name"),
            "main",
            cwd=self.repository,
        )
        with self.assertRaises(WorkshopError) as ambiguous:
            self.manager.open(
                "duplicate-name",
                code_path=self.git_path,
            )
        self.assertEqual(ambiguous.exception.code, "ambiguous_worktree")

    def test_github_repository_spec_binds_the_selected_remote(self) -> None:
        cases = {
            "https://github.com/tmcclell/workshop_puppets.git": (
                "tmcclell/workshop_puppets"
            ),
            "git@github.com:tmcclell/workshop_puppets.git": (
                "tmcclell/workshop_puppets"
            ),
            "ssh://git@ghe.example.invalid/tmcclell/workshop_puppets.git": (
                "ghe.example.invalid/tmcclell/workshop_puppets"
            ),
        }
        for remote_url, expected in cases.items():
            with self.subTest(remote_url=remote_url):
                self._git(
                    "remote",
                    "set-url",
                    "origin",
                    remote_url,
                    cwd=self.repository,
                )
                self.assertEqual(
                    self.manager._github_repository_spec(
                        self.repository,
                        "origin",
                    ),
                    expected,
                )

    def test_open_plans_exact_registered_path_without_launching(self) -> None:
        worktree = self._create_feature("open-flow")
        code_path = self.base / "code-test.exe"
        code_path.write_bytes(b"test executable")

        plan = self.manager.open("open-flow", code_path=code_path)

        self.assertEqual(plan["status"], "planned")
        self.assertEqual(
            plan["commands"][0]["argv"],
            [str(code_path), "--reuse-window", str(worktree)],
        )

        run_checked = self.manager._run_checked

        def run_command(executable, argv, cwd):
            if executable == code_path:
                return subprocess.CompletedProcess(
                    [str(executable), *argv],
                    0,
                    "",
                    "",
                )
            return run_checked(executable, argv, cwd)

        with patch.object(
            self.manager,
            "_run_checked",
            side_effect=run_command,
        ) as run:
            applied = self.manager.open(
                "open-flow",
                code_path=code_path,
                apply=True,
            )
        self.assertEqual(applied["status"], "applied")
        run.assert_any_call(
            code_path,
            ["--reuse-window", str(worktree)],
            worktree,
        )

    def test_stale_registration_is_rejected_then_pruned(self) -> None:
        worktree = self._create_feature("stale-flow")
        shutil.rmtree(worktree)

        stale = self.manager._records()
        stale_record = next(
            item for item in stale if item.branch == "feature/stale-flow"
        )
        self.assertTrue(stale_record.prunable)
        with self.assertRaises(WorkshopError) as error:
            self.manager.remove(
                "stale-flow",
                allow_unmerged=True,
                allow_unarchived=True,
            )
        self.assertEqual(
            error.exception.code,
            "stale_worktree_registration",
        )

        result = self.manager.prune(apply=True)

        self.assertEqual(result["status"], "applied")
        self.assertFalse(
            any(
                record.branch == "feature/stale-flow"
                for record in self.manager._records()
            )
        )

    def _create_feature(self, name: str) -> Path:
        result = self.manager.create(
            name,
            branch=f"feature/{name}",
            apply=True,
        )
        return Path(result["destination"])

    def _commit_feature(self, worktree: Path, filename: str) -> str:
        (worktree / filename).write_text(filename + "\n", encoding="utf-8")
        self._git("add", filename, cwd=worktree)
        self._git("commit", "-m", f"add {filename}", cwd=worktree)
        return self._git("rev-parse", "HEAD", cwd=worktree).stdout.strip()

    def _merge_feature(self, branch: str) -> str:
        self._git(
            "merge", "--no-ff", branch, "-m", f"merge {branch}", cwd=self.repository
        )
        merge_commit = self._git(
            "rev-parse",
            "HEAD",
            cwd=self.repository,
        ).stdout.strip()
        self._git("push", "origin", "main", cwd=self.repository)
        return merge_commit

    def _completed_pr(
        self,
        worktree: Path,
        merge_commit: str,
    ) -> tuple[dict, list[dict]]:
        head = self._git("rev-parse", "HEAD", cwd=worktree).stdout.strip()
        return (
            {
                "number": 17,
                "url": "https://example.invalid/pull/17",
                "state": "MERGED",
                "headRefOid": head,
                "baseRefName": "main",
                "mergeCommit": {"oid": merge_commit},
                "isDraft": False,
                "reviewDecision": "APPROVED",
            },
            [{"name": "Offline checks", "bucket": "pass", "state": "SUCCESS"}],
        )

    def _ref_exists(self, ref: str) -> bool:
        return (
            self._git(
                "show-ref",
                "--verify",
                "--quiet",
                ref,
                cwd=self.repository,
                check=False,
            ).returncode
            == 0
        )

    @staticmethod
    def _read_command() -> dict:
        return {
            "action": "command",
            "argv": ["git", "status"],
            "cwd": ".",
            "mutates": False,
        }

    @staticmethod
    def _git(
        *arguments: str,
        cwd: Path,
        check: bool = True,
    ) -> subprocess.CompletedProcess[str]:
        process = subprocess.run(
            ["git", *arguments],
            cwd=cwd,
            text=True,
            encoding="utf-8",
            capture_output=True,
            shell=False,
            check=False,
        )
        if check and process.returncode != 0:
            raise AssertionError(f"git {' '.join(arguments)} failed:\n{process.stderr}")
        return process
