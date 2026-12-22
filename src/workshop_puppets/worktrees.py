from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from workshop_puppets.errors import WorkshopError

_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
_REMOTE_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")
_WINDOWS_RESERVED = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{index}" for index in range(1, 10)),
    *(f"LPT{index}" for index in range(1, 10)),
}
_SUCCESSFUL_CHECK_BUCKETS = {"pass"}


@dataclass(frozen=True)
class WorktreeRecord:
    path: Path
    head: str | None
    branch: str | None
    detached: bool
    bare: bool
    locked: bool
    lock_reason: str | None
    prunable: bool
    prune_reason: str | None

    @property
    def name(self) -> str:
        return self.path.name


class WorktreeManager:
    def __init__(
        self,
        repository: Path,
        *,
        worktrees_root: Path | None = None,
        git_path: Path | None = None,
        gh_path: Path | None = None,
    ) -> None:
        self.git = self._resolve_executable(git_path, "git")
        self._provided_gh = gh_path
        self.repository = repository.resolve()
        self._require_repository()
        self.main_root = self._main_repository_root()
        self.worktrees_root = self._resolve_worktrees_root(worktrees_root)

    def list(self) -> dict[str, Any]:
        records = self._records()
        items = [self._record_details(record) for record in records]
        orphans = self._orphan_details(records)
        return {
            "status": "valid",
            "operation": "list",
            "read_only": True,
            "applied": False,
            "repository": str(self.repository),
            "main_repository": str(self.main_root),
            "worktrees_root": str(self.worktrees_root),
            "worktrees": items,
            "orphans": orphans,
            "commands": [
                self._command_plan(
                    self.git,
                    ["worktree", "list", "--porcelain", "-z"],
                    self.repository,
                    mutates=False,
                )
            ],
        }

    def create(
        self,
        name: str,
        *,
        branch: str,
        base: str = "main",
        remote: str = "origin",
        update_base: bool = False,
        apply: bool = False,
        expected_plan_sha256: str | None = None,
    ) -> dict[str, Any]:
        safe_name = self._validate_name(name)
        safe_branch = self._validate_ref(branch, kind="branch")
        safe_base = self._validate_ref(base, kind="branch")
        safe_remote = self._validate_remote(remote)
        destination = self._destination(safe_name)
        if destination.exists() or destination.is_symlink():
            raise WorkshopError(
                f"Worktree destination already exists: {destination}",
                code="worktree_destination_exists",
            )
        if self._ref_exists(f"refs/heads/{safe_branch}"):
            raise WorkshopError(
                f"Branch already exists: {safe_branch}",
                code="worktree_branch_exists",
            )
        if update_base:
            self._require_remote(safe_remote)
            start_point = f"refs/remotes/{safe_remote}/{safe_base}"
            base_commit = self._remote_ref_commit(safe_remote, safe_base)
            fetch = self._command_plan(
                self.git,
                [
                    "fetch",
                    "--prune",
                    "--no-tags",
                    safe_remote,
                    f"+{base_commit}:refs/remotes/{safe_remote}/{safe_base}",
                ],
                self.main_root,
                mutates=True,
            )
        else:
            start_point = f"refs/heads/{safe_base}"
            if not self._ref_exists(start_point):
                raise WorkshopError(
                    f"Base branch does not exist: {safe_base}",
                    code="worktree_base_missing",
                )
            base_commit = self._commit_hash(start_point)
            fetch = None
        commands = []
        if fetch is not None:
            commands.append(fetch)
        if not self.worktrees_root.exists():
            commands.append(
                {
                    "action": "mkdir",
                    "path": str(self.worktrees_root),
                    "mutates": True,
                }
            )
        add_command = self._command_plan(
            self.git,
            [
                "worktree",
                "add",
                "-b",
                safe_branch,
                "--",
                str(destination),
                base_commit,
            ],
            self.main_root,
            mutates=True,
        )
        commands.append(add_command)
        plan = self._planned("create", commands) | {
            "destination": str(destination),
            "branch": safe_branch,
            "base": safe_base,
            "base_commit": base_commit,
            "start_point": start_point,
            "update_base": update_base,
        }
        self._verify_expected_plan(plan, expected_plan_sha256)
        if not apply:
            return plan
        if not self.worktrees_root.exists():
            self.worktrees_root.mkdir(parents=True, exist_ok=False)
        if update_base:
            self._run_checked(
                self.git,
                fetch["argv"][1:],
                self.main_root,
            )
            if not self._ref_exists(start_point):
                raise WorkshopError(
                    f"Fetched base ref is unavailable: {start_point}",
                    code="worktree_base_missing",
                )
            if self._commit_hash(start_point) != base_commit:
                raise WorkshopError(
                    "Fetched base ref changed from the reviewed remote commit.",
                    code="worktree_plan_changed",
                )
        self._run_checked(self.git, add_command["argv"][1:], self.main_root)
        return self._applied("create", commands) | {
            "destination": str(destination),
            "branch": safe_branch,
            "base": safe_base,
            "base_commit": base_commit,
            "start_point": start_point,
            "update_base": update_base,
        }

    def open(
        self,
        selector: str,
        *,
        apply: bool = False,
        code_path: Path | None = None,
        expected_plan_sha256: str | None = None,
    ) -> dict[str, Any]:
        record = self._select(selector)
        executable = self._resolve_executable(code_path, "code")
        command = self._command_plan(
            executable,
            ["--reuse-window", str(record.path)],
            record.path,
            mutates=True,
        )
        plan = self._planned("open", [command]) | {
            "worktree": self._record_reference(record)
        }
        self._verify_expected_plan(plan, expected_plan_sha256)
        if not apply:
            return plan
        self._run_checked(executable, command["argv"][1:], record.path)
        return self._applied("open", [command]) | {
            "worktree": self._record_reference(record)
        }

    def complete(
        self,
        selector: str,
        *,
        archive_tag: str | None = None,
        remote: str = "origin",
    ) -> dict[str, Any]:
        record = self._select(selector)
        tag = (
            self._validate_ref(archive_tag, kind="tag")
            if archive_tag is not None
            else None
        )
        completion = self._inspect_completion(record, remote)
        archive_plan = None
        if completion["ready"] and tag is not None:
            tag_state = self._tag_state(
                tag,
                expected_commit=completion["merge_commit"],
            )
            if tag_state["exists"] and not tag_state["matches"]:
                completion["ready"] = False
                completion["reasons"].append(tag_state["reason"])
            if completion["ready"]:
                archive_plan = {
                    "status": "ready",
                    "operation": "archive",
                    "worktree": selector,
                    "archive_tag": tag,
                    "commands": self._archive_commands(
                        record,
                        tag,
                        completion["merge_commit"],
                        remote,
                        tag_state,
                        push_tag=False,
                    ),
                }
        return completion | {
            "operation": "complete",
            "status": "ready" if completion["ready"] else "blocked",
            "read_only": True,
            "applied": False,
            "archive_plan": archive_plan,
        }

    def archive(
        self,
        selector: str,
        archive_tag: str,
        *,
        remote: str = "origin",
        push_tag: bool = False,
        apply: bool = False,
        expected_plan_sha256: str | None = None,
    ) -> dict[str, Any]:
        record = self._select(selector)
        tag = self._validate_ref(archive_tag, kind="tag")
        completion = self._inspect_completion(record, remote)
        if not completion["ready"]:
            blocked = completion | {
                "operation": "archive",
                "status": "blocked",
                "read_only": True,
                "applied": False,
            }
            self._verify_expected_plan(blocked, expected_plan_sha256)
            return blocked
        tag_state = self._tag_state(tag, expected_commit=completion["merge_commit"])
        if tag_state["exists"] and not tag_state["matches"]:
            raise WorkshopError(
                tag_state["reason"],
                code="archive_tag_conflict",
                details={"tag": tag},
            )
        commands = self._archive_commands(
            record,
            tag,
            completion["merge_commit"],
            remote,
            tag_state,
            push_tag=push_tag,
        )
        plan = self._planned("archive", commands) | {
            "worktree": self._record_reference(record),
            "archive_tag": tag,
            "merge_commit": completion["merge_commit"],
            "push_tag": push_tag,
            "tag_state": tag_state,
            "completion": completion,
        }
        self._verify_expected_plan(plan, expected_plan_sha256)
        if not apply:
            return plan
        for command in commands:
            if command["action"] != "command" or not command["mutates"]:
                continue
            self._run_checked(
                Path(command["argv"][0]),
                command["argv"][1:],
                Path(command["cwd"]),
            )
        return self._applied("archive", commands) | {
            "worktree": self._record_reference(record),
            "archive_tag": tag,
            "merge_commit": completion["merge_commit"],
            "push_tag": push_tag,
            "tag_state": tag_state,
            "completion": completion,
        }

    def remove(
        self,
        selector: str,
        *,
        archive_tag: str | None = None,
        remote: str = "origin",
        delete_branch: bool = False,
        allow_dirty: bool = False,
        allow_unmerged: bool = False,
        allow_unarchived: bool = False,
        apply: bool = False,
        expected_plan_sha256: str | None = None,
    ) -> dict[str, Any]:
        record = self._select(selector)
        self._require_removable_worktree(record)
        tag = (
            self._validate_ref(archive_tag, kind="tag")
            if archive_tag is not None
            else None
        )
        if tag is None and not allow_unarchived:
            raise WorkshopError(
                "Removal requires --archive-tag unless unarchived state is "
                "explicitly allowed.",
                code="archive_tag_required",
            )
        completion = None
        if allow_unmerged:
            if record.prunable or record.branch is None:
                raise WorkshopError(
                    "An unmerged override cannot remove detached or "
                    "prunable worktrees.",
                    code="unsafe_worktree_override",
                )
        else:
            completion = self._inspect_completion(
                record,
                remote,
                allow_dirty=allow_dirty,
            )
            if not completion["ready"]:
                blocked = completion | {
                    "operation": "remove",
                    "status": "blocked",
                    "read_only": True,
                    "applied": False,
                }
                self._verify_expected_plan(blocked, expected_plan_sha256)
                return blocked
        expected_commit = completion["merge_commit"] if completion else record.head
        if allow_unarchived:
            if tag is not None:
                tag_state = self._tag_state(tag, expected_commit=expected_commit)
            else:
                tag_state = {"exists": False, "matches": False, "reason": "not checked"}
        else:
            if tag is None:
                raise WorkshopError(
                    "Removal requires a verified archive tag.",
                    code="archive_tag_required",
                )
            tag_state = self._tag_state(tag, expected_commit=expected_commit)
            if not tag_state["exists"] or not tag_state["matches"]:
                raise WorkshopError(
                    tag_state["reason"],
                    code="archive_required",
                    details={"tag": tag},
                )
        dirty = self._is_dirty(record)
        if dirty and not allow_dirty:
            raise WorkshopError(
                "Cannot remove a dirty worktree.",
                code="dirty_worktree",
            )
        remove_args = ["worktree", "remove"]
        if allow_dirty:
            remove_args.append("--force")
        remove_args.extend(["--", str(record.path)])
        commands = [
            self._command_plan(
                self.git,
                remove_args,
                self.main_root,
                mutates=True,
            )
        ]
        if delete_branch:
            if record.branch is None:
                raise WorkshopError(
                    "Branch deletion requires a named branch.",
                    code="detached_worktree",
                )
            commands.append(
                self._command_plan(
                    self.git,
                    ["branch", "-d", "--", record.branch],
                    self.main_root,
                    mutates=True,
                )
            )
        plan = self._planned("remove", commands) | {
            "worktree": self._record_reference(record),
            "archive_tag": tag,
            "delete_branch": delete_branch,
            "overrides": {
                "dirty": allow_dirty,
                "unmerged": allow_unmerged,
                "unarchived": allow_unarchived,
            },
            "tag_state": tag_state,
            "completion": completion,
        }
        self._verify_expected_plan(plan, expected_plan_sha256)
        if not apply:
            return plan
        self._run_checked(
            self.git,
            commands[0]["argv"][1:],
            self.main_root,
        )
        if record.path.exists() or record.path.is_symlink():
            raise WorkshopError(
                f"Git removed the registration but left a directory: {record.path}",
                code="residual_worktree_directory",
                details={
                    "path": str(record.path),
                    "next_action": "Close processes using the path, inspect it, "
                    "and only remove an empty orphan through prune.",
                },
            )
        if delete_branch:
            self._run_checked(
                self.git,
                commands[1]["argv"][1:],
                self.main_root,
            )
        return self._applied("remove", commands) | {
            "worktree": self._record_reference(record),
            "archive_tag": tag,
            "delete_branch": delete_branch,
            "overrides": {
                "dirty": allow_dirty,
                "unmerged": allow_unmerged,
                "unarchived": allow_unarchived,
            },
            "tag_state": tag_state,
            "completion": completion,
        }

    def prune(
        self,
        *,
        remove_empty_orphans: bool = False,
        apply: bool = False,
        expected_plan_sha256: str | None = None,
    ) -> dict[str, Any]:
        records = self._records()
        orphans = self._orphan_details(records)
        cleanup = []
        if remove_empty_orphans:
            for orphan in orphans:
                if orphan["safe_empty"]:
                    cleanup.append(
                        {
                            "action": "rmdir",
                            "path": orphan["path"],
                            "mutates": True,
                        }
                    )
        plan_command = self._command_plan(
            self.git,
            [
                "worktree",
                "prune",
                "--dry-run",
                "--verbose",
                "--expire=now",
            ],
            self.main_root,
            mutates=False,
        )
        result = self._run(self.git, plan_command["argv"][1:], self.main_root)
        if result.returncode != 0:
            raise self._command_error(result)
        plan = self._planned("prune", [plan_command, *cleanup]) | {
            "worktrees_before": len(records),
            "orphans": orphans,
            "prune_output": result.stdout.strip(),
        }
        self._verify_expected_plan(plan, expected_plan_sha256)
        if not apply:
            return plan
        apply_command = self._command_plan(
            self.git,
            ["worktree", "prune", "--verbose", "--expire=now"],
            self.main_root,
            mutates=True,
        )
        self._run_checked(
            self.git,
            apply_command["argv"][1:],
            self.main_root,
        )
        removed = []
        for action in cleanup:
            path = Path(action["path"])
            self._assert_safe_path(path)
            if path.is_symlink() or path.is_junction():
                raise WorkshopError(
                    f"Refusing to remove a linked orphan: {path}",
                    code="unsafe_path",
                )
            self._assert_beneath_root(path)
            if not path.exists():
                continue
            if any(path.iterdir()):
                raise WorkshopError(
                    f"Orphan became non-empty before cleanup: {path}",
                    code="unsafe_orphan_cleanup",
                )
            path.rmdir()
            removed.append(str(path))
        return self._applied("prune", [apply_command, *cleanup]) | {
            "worktrees_before": len(records),
            "orphans": orphans,
            "removed_empty_orphans": removed,
        }

    def _inspect_completion(
        self,
        record: WorktreeRecord,
        remote: str,
        *,
        allow_dirty: bool = False,
    ) -> dict[str, Any]:
        if self._same_path(record.path, self.main_root):
            raise WorkshopError(
                "The main repository cannot be completed or archived as a worktree.",
                code="unsafe_worktree_target",
            )
        safe_remote = self._validate_remote(remote)
        self._require_remote(safe_remote)
        reasons = []
        dirty = self._is_dirty(record)
        if not record.path.exists() or not record.path.is_dir():
            reasons.append("worktree path is unavailable")
        if record.branch is None or record.detached:
            reasons.append("worktree is detached")
        if record.locked:
            reasons.append("worktree is locked")
        if record.prunable:
            reasons.append("worktree registration is prunable")
        if dirty and not allow_dirty:
            reasons.append("worktree is dirty")
        if reasons:
            return {
                "ready": False,
                "reasons": reasons,
                "worktree": self._record_reference(record),
                "commands": self._completion_commands(record),
            }
        gh = self._resolve_executable(self._provided_gh, "gh")
        pull_request, pr_command = self._load_pull_request(
            gh,
            record,
            safe_remote,
        )
        commands = [*self._completion_commands(record), pr_command]
        checks: list[dict[str, Any]] = []
        merge_commit = None
        if pull_request is None:
            reasons.append("no pull request matches the current branch head")
        else:
            if pull_request.get("state") != "MERGED":
                reasons.append("pull request is not merged")
            if pull_request.get("reviewDecision") == "CHANGES_REQUESTED":
                reasons.append("pull request has a changes-requested review")
            merge = pull_request.get("mergeCommit")
            if isinstance(merge, dict):
                merge_commit = merge.get("oid")
            if not isinstance(merge_commit, str) or not merge_commit:
                reasons.append("merged pull request has no merge commit")
            elif not self._commit_exists(record.path, merge_commit):
                reasons.append("merge commit is not present; fetch the remote base")
            if pull_request.get("headRefOid") != record.head:
                reasons.append("pull request head does not match the local branch head")
            number = pull_request.get("number")
            if not isinstance(number, int) or isinstance(number, bool):
                reasons.append("pull request has an invalid number")
            else:
                checks, check_command = self._load_checks(
                    gh,
                    record,
                    safe_remote,
                    number,
                )
                commands.append(check_command)
                failures = [
                    str(check.get("name", "unnamed"))
                    for check in checks
                    if str(check.get("bucket", "")).lower()
                    not in _SUCCESSFUL_CHECK_BUCKETS
                ]
                if failures:
                    reasons.append(f"checks did not succeed: {', '.join(failures)}")
        return {
            "ready": not reasons,
            "reasons": reasons,
            "worktree": self._record_reference(record),
            "head_commit": record.head,
            "remote": safe_remote,
            "pull_request": pull_request,
            "checks": checks,
            "merge_commit": merge_commit,
            "commands": commands,
        }

    def _load_pull_request(
        self,
        gh: Path,
        record: WorktreeRecord,
        remote: str,
    ) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        repository = self._github_repository_spec(record.path, remote)
        fields = (
            "number,url,state,headRefOid,baseRefName,mergeCommit,isDraft,reviewDecision"
        )
        argv = [
            "pr",
            "list",
            "--head",
            record.branch or "",
            "--state",
            "all",
            "--limit",
            "20",
            "--repo",
            repository,
            "--json",
            fields,
        ]
        command = self._command_plan(gh, argv, record.path, mutates=False)
        result = self._run_checked(gh, argv, record.path)
        try:
            pull_requests = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise WorkshopError(
                "GitHub CLI returned invalid pull-request JSON.",
                code="invalid_gh_output",
            ) from exc
        if not isinstance(pull_requests, list):
            raise WorkshopError(
                "GitHub CLI returned an unexpected pull-request shape.",
                code="invalid_gh_output",
            )
        matching = [
            item
            for item in pull_requests
            if isinstance(item, dict) and item.get("headRefOid") == record.head
        ]
        if not matching:
            return None, command
        matching.sort(key=lambda item: 0 if item.get("state") == "MERGED" else 1)
        return matching[0], command

    def _load_checks(
        self,
        gh: Path,
        record: WorktreeRecord,
        remote: str,
        number: int,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        repository = self._github_repository_spec(record.path, remote)
        argv = [
            "pr",
            "checks",
            str(number),
            "--repo",
            repository,
            "--json",
            "name,state,bucket,link,workflow",
        ]
        command = self._command_plan(gh, argv, record.path, mutates=False)
        result = self._run(gh, argv, record.path)
        if result.returncode != 0 and not result.stdout.strip():
            raise self._command_error(result)
        try:
            checks = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise WorkshopError(
                "GitHub CLI returned invalid pull-request check JSON.",
                code="invalid_gh_output",
            ) from exc
        if not isinstance(checks, list) or not all(
            isinstance(item, dict) for item in checks
        ):
            raise WorkshopError(
                "GitHub CLI returned an unexpected pull-request check shape.",
                code="invalid_gh_output",
            )
        return checks, command

    def _github_repository_spec(self, cwd: Path, remote: str) -> str:
        url = self._run_checked(
            self.git,
            ["remote", "get-url", "--", remote],
            cwd,
        ).stdout.strip()
        if "://" in url:
            parsed = urlsplit(url)
            host = parsed.hostname
            path = parsed.path
        else:
            if "@" not in url or ":" not in url:
                raise WorkshopError(
                    f"Git remote is not a supported GitHub URL: {url}",
                    code="unsupported_remote_url",
                )
            authority, path = url.split(":", 1)
            host = authority.rsplit("@", 1)[-1]
        parts = [part for part in path.strip("/").split("/") if part]
        if host is None or len(parts) != 2:
            raise WorkshopError(
                f"Git remote is not a supported GitHub URL: {url}",
                code="unsupported_remote_url",
            )
        repository = parts[1].removesuffix(".git")
        if not repository:
            raise WorkshopError(
                f"Git remote is not a supported GitHub URL: {url}",
                code="unsupported_remote_url",
            )
        if host.lower() == "github.com":
            return f"{parts[0]}/{repository}"
        return f"{host}/{parts[0]}/{repository}"

    def _archive_commands(
        self,
        record: WorktreeRecord,
        tag: str,
        merge_commit: str,
        remote: str,
        tag_state: dict[str, Any],
        *,
        push_tag: bool,
    ) -> list[dict[str, Any]]:
        commands = []
        if not tag_state["exists"]:
            message = f"Archive {record.branch} at merged commit {merge_commit}"
            commands.append(
                self._command_plan(
                    self.git,
                    [
                        "tag",
                        "-a",
                        "-m",
                        message,
                        "--",
                        tag,
                        merge_commit,
                    ],
                    self.main_root,
                    mutates=True,
                )
            )
        if push_tag:
            commands.append(
                self._command_plan(
                    self.git,
                    [
                        "push",
                        remote,
                        f"refs/tags/{tag}:refs/tags/{tag}",
                    ],
                    self.main_root,
                    mutates=True,
                )
            )
        return commands

    def _tag_state(
        self,
        tag: str,
        *,
        expected_commit: str | None,
    ) -> dict[str, Any]:
        ref = f"refs/tags/{tag}"
        if not self._ref_exists(ref):
            return {
                "exists": False,
                "matches": True,
                "annotated": False,
                "target": None,
                "reason": "tag does not exist",
            }
        tag_type = self._run_checked(
            self.git,
            ["cat-file", "-t", ref],
            self.main_root,
        ).stdout.strip()
        target = self._run_checked(
            self.git,
            ["rev-parse", f"{ref}^{{commit}}"],
            self.main_root,
        ).stdout.strip()
        matches = tag_type == "tag" and (
            expected_commit is None or target == expected_commit
        )
        reason = "verified annotated tag"
        if tag_type != "tag":
            reason = "existing archive tag is lightweight, not annotated"
        elif expected_commit is not None and target != expected_commit:
            reason = "existing archive tag points to a different commit"
        return {
            "exists": True,
            "matches": matches,
            "annotated": tag_type == "tag",
            "target": target,
            "reason": reason,
        }

    def _completion_commands(
        self,
        record: WorktreeRecord,
    ) -> list[dict[str, Any]]:
        return [
            self._command_plan(
                self.git,
                ["status", "--porcelain=v1", "--untracked-files=all", "-z"],
                record.path,
                mutates=False,
            ),
            self._command_plan(
                self.git,
                ["rev-parse", "HEAD"],
                record.path,
                mutates=False,
            ),
        ]

    def _require_removable_worktree(self, record: WorktreeRecord) -> None:
        if self._same_path(record.path, self.main_root):
            raise WorkshopError(
                "The main repository cannot be removed.",
                code="unsafe_worktree_target",
            )
        if self._same_path(record.path, self.repository):
            raise WorkshopError(
                "The current worktree cannot remove itself.",
                code="unsafe_worktree_target",
            )
        if record.locked:
            raise WorkshopError(
                "Locked worktrees are not removable through this command.",
                code="locked_worktree",
            )
        if record.prunable:
            raise WorkshopError(
                "Prunable metadata must be handled by the prune operation first.",
                code="stale_worktree_registration",
            )
        self._assert_beneath_root(record.path)
        if any(
            not self._same_path(other.path, record.path)
            and self._is_beneath(other.path, record.path)
            for other in self._records()
        ):
            raise WorkshopError(
                "A worktree containing another registered worktree cannot be removed.",
                code="unsafe_worktree_target",
            )

    def _record_details(self, record: WorktreeRecord) -> dict[str, Any]:
        details = self._record_reference(record)
        if record.path.exists():
            details["dirty"] = self._is_dirty(record)
            details["tracking"] = self._tracking(record)
        else:
            details["dirty"] = None
            details["tracking"] = None
        details["is_main"] = self._same_path(record.path, self.main_root)
        details["is_current"] = self._same_path(record.path, self.repository)
        return details

    def _record_reference(self, record: WorktreeRecord) -> dict[str, Any]:
        return {
            "path": str(record.path),
            "name": record.name,
            "head": record.head,
            "branch": record.branch,
            "detached": record.detached,
            "bare": record.bare,
            "locked": record.locked,
            "lock_reason": record.lock_reason,
            "prunable": record.prunable,
            "prune_reason": record.prune_reason,
        }

    def _tracking(self, record: WorktreeRecord) -> dict[str, Any] | None:
        upstream = self._run(
            self.git,
            ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}"],
            record.path,
        )
        if upstream.returncode != 0:
            return None
        count = self._run_checked(
            self.git,
            ["rev-list", "--left-right", "--count", "HEAD...@{upstream}"],
            record.path,
        ).stdout.strip()
        ahead, behind = (int(value) for value in count.split())
        return {
            "upstream": upstream.stdout.strip(),
            "ahead": ahead,
            "behind": behind,
        }

    def _is_dirty(self, record: WorktreeRecord) -> bool:
        if not record.path.exists():
            return False
        result = self._run_checked(
            self.git,
            ["status", "--porcelain=v1", "--untracked-files=all", "-z"],
            record.path,
        )
        return bool(result.stdout)

    def _records(self) -> list[WorktreeRecord]:
        result = self._run_checked(
            self.git,
            ["worktree", "list", "--porcelain", "-z"],
            self.repository,
        )
        records = []
        current: dict[str, Any] = {}
        for field in result.stdout.split("\0"):
            if field:
                if field.startswith("worktree "):
                    current["path"] = Path(field.removeprefix("worktree "))
                elif field.startswith("HEAD "):
                    current["head"] = field.removeprefix("HEAD ")
                elif field.startswith("branch "):
                    branch = field.removeprefix("branch ")
                    current["branch"] = (
                        branch.removeprefix("refs/heads/")
                        if branch.startswith("refs/heads/")
                        else branch
                    )
                elif field == "detached":
                    current["detached"] = True
                elif field == "bare":
                    current["bare"] = True
                elif field.startswith("locked"):
                    current["locked"] = True
                    current["lock_reason"] = field.removeprefix("locked").strip()
                elif field.startswith("prunable"):
                    current["prunable"] = True
                    current["prune_reason"] = field.removeprefix("prunable").strip()
            elif current:
                path = current.pop("path")
                records.append(
                    WorktreeRecord(
                        path=self._resolve_existing_path(path),
                        head=current.pop("head", None),
                        branch=current.pop("branch", None),
                        detached=current.pop("detached", False),
                        bare=current.pop("bare", False),
                        locked=current.pop("locked", False),
                        lock_reason=current.pop("lock_reason", None),
                        prunable=current.pop("prunable", False),
                        prune_reason=current.pop("prune_reason", None),
                    )
                )
                current = {}
        if current:
            raise WorkshopError(
                "Git returned incomplete worktree porcelain output.",
                code="invalid_git_output",
            )
        return records

    def _select(self, selector: str) -> WorktreeRecord:
        if not selector or selector in {".", ".."} or "\0" in selector:
            raise WorkshopError(
                "Worktree selector must be a branch or registered directory name.",
                code="invalid_worktree_selector",
            )
        matches = [
            record
            for record in self._records()
            if selector == record.name or selector == record.branch
        ]
        if not matches:
            raise WorkshopError(
                f"Worktree selector is not registered: {selector}",
                code="unknown_worktree",
            )
        if len(matches) > 1:
            raise WorkshopError(
                f"Worktree selector is ambiguous: {selector}",
                code="ambiguous_worktree",
            )
        return matches[0]

    def _orphan_details(
        self,
        records: list[WorktreeRecord],
    ) -> list[dict[str, Any]]:
        if not self.worktrees_root.exists():
            return []
        registered = {
            self._path_key(record.path)
            for record in records
            if self._is_beneath(record.path, self.worktrees_root)
        }
        orphans = []
        for child in sorted(self.worktrees_root.iterdir(), key=lambda item: item.name):
            symlink = child.is_symlink()
            junction = child.is_junction()
            display_path = child if symlink or junction else child.resolve(strict=False)
            key = (
                self._path_key(child)
                if symlink or junction
                else self._path_key(child.resolve(strict=False))
            )
            if key in registered:
                continue
            safe_empty = False
            reason = "registered-root child is not a Git worktree"
            if symlink:
                reason = "symlink child is never eligible for cleanup"
            elif junction:
                reason = "junction child is never eligible for cleanup"
            elif child.is_dir():
                safe_empty = not any(child.iterdir())
                if not safe_empty:
                    reason = "orphan is non-empty; inspect it manually"
            else:
                reason = "orphan is not a directory"
            orphans.append(
                {
                    "path": str(display_path.absolute()),
                    "name": child.name,
                    "symlink": symlink,
                    "directory": child.is_dir(),
                    "safe_empty": safe_empty,
                    "reason": reason,
                }
            )
        return orphans

    def _destination(self, name: str) -> Path:
        destination = self.worktrees_root / name
        self._assert_safe_path(destination)
        self._assert_beneath_root(destination)
        if destination == destination.parent:
            raise WorkshopError(
                "Worktree destination cannot be a filesystem root.",
                code="unsafe_path",
            )
        return destination

    def _resolve_worktrees_root(self, value: Path | None) -> Path:
        if value is None:
            root = self.main_root.parent / f"{self.main_root.name}.worktrees"
        else:
            path = value.expanduser()
            if ".." in path.parts:
                raise WorkshopError(
                    "The worktrees root cannot contain parent traversal.",
                    code="unsafe_path",
                )
            if path.drive and not path.is_absolute():
                raise WorkshopError(
                    "Drive-relative worktrees roots are not accepted.",
                    code="unsafe_path",
                )
            root = path if path.is_absolute() else self.main_root / path
        self._assert_safe_path(root)
        resolved = root.resolve(strict=False)
        if resolved.parent == resolved:
            raise WorkshopError(
                "The worktrees root cannot be a filesystem root.",
                code="unsafe_path",
            )
        if resolved.exists() and not resolved.is_dir():
            raise WorkshopError(
                "The worktrees root must be a directory.",
                code="unsafe_path",
            )
        for worktree in self._records():
            if self._is_within(resolved, worktree.path) or self._is_within(
                self.main_root, resolved
            ):
                raise WorkshopError(
                    "The worktrees root cannot overlap a registered repository.",
                    code="unsafe_path",
                )
            if self._same_path(worktree.path, resolved):
                raise WorkshopError(
                    "The worktrees root cannot be a registered worktree.",
                    code="unsafe_path",
                )
        return resolved

    def _main_repository_root(self) -> Path:
        common = self._run_checked(
            self.git,
            ["rev-parse", "--git-common-dir"],
            self.repository,
        ).stdout.strip()
        common_path = Path(common)
        if not common_path.is_absolute():
            common_path = self.repository / common_path
        common_path = common_path.resolve()
        if common_path.name != ".git":
            raise WorkshopError(
                "Bare or nonstandard Git common directories are unsupported.",
                code="unsupported_repository_layout",
            )
        return common_path.parent

    def _require_repository(self) -> None:
        result = self._run(
            self.git,
            ["rev-parse", "--show-toplevel"],
            self.repository,
        )
        if result.returncode != 0:
            raise WorkshopError(
                f"Not inside a Git repository: {self.repository}",
                code="not_git_repository",
            )
        top = Path(result.stdout.strip()).resolve()
        if not self._same_path(top, self.repository):
            raise WorkshopError(
                "The launcher repository root must be the Git worktree root.",
                code="invalid_repository_root",
            )

    def _require_remote(self, remote: str) -> None:
        result = self._run(
            self.git,
            ["remote", "get-url", "--", remote],
            self.main_root,
        )
        if result.returncode != 0:
            raise WorkshopError(
                f"Git remote does not exist: {remote}",
                code="missing_remote",
            )

    def _ref_exists(self, ref: str) -> bool:
        return (
            self._run(
                self.git,
                ["show-ref", "--verify", "--quiet", ref],
                self.main_root,
            ).returncode
            == 0
        )

    def _remote_ref_commit(self, remote: str, branch: str) -> str:
        result = self._run_checked(
            self.git,
            ["ls-remote", "--exit-code", remote, f"refs/heads/{branch}"],
            self.main_root,
        )
        lines = [line for line in result.stdout.splitlines() if line.strip()]
        if len(lines) != 1:
            raise WorkshopError(
                f"Remote base branch is unavailable: {remote}/{branch}",
                code="worktree_base_missing",
            )
        commit = lines[0].split(maxsplit=1)[0]
        return self._validate_commit_hash(commit)

    def _commit_hash(self, ref: str) -> str:
        commit = self._run_checked(
            self.git,
            ["rev-parse", f"{ref}^{{commit}}"],
            self.main_root,
        ).stdout.strip()
        return self._validate_commit_hash(commit)

    @staticmethod
    def _validate_commit_hash(commit: str) -> str:
        if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit):
            raise WorkshopError(
                "Git returned an invalid commit object ID.",
                code="invalid_git_output",
                details={"commit": commit},
            )
        return commit

    def _commit_exists(self, cwd: Path, commit: str) -> bool:
        return (
            self._run(
                self.git,
                ["cat-file", "-e", f"{commit}^{{commit}}"],
                cwd,
            ).returncode
            == 0
        )

    def _validate_name(self, name: str) -> str:
        stem = name.split(".", 1)[0].upper()
        if (
            not _NAME_PATTERN.fullmatch(name)
            or name.endswith((" ", "."))
            or stem in _WINDOWS_RESERVED
            or name in {".", ".."}
            or Path(name).is_absolute()
            or "/" in name
            or "\\" in name
        ):
            raise WorkshopError(
                "Worktree names must be one portable path component.",
                code="invalid_worktree_name",
            )
        return name

    def _validate_ref(self, value: str, *, kind: str) -> str:
        if (
            not value
            or value.startswith("-")
            or any(character.isspace() or ord(character) < 32 for character in value)
        ):
            raise WorkshopError(
                f"Invalid {kind} name: {value}",
                code=f"invalid_{kind}_name",
            )
        if kind == "branch":
            argv = ["check-ref-format", "--branch", value]
        else:
            argv = ["check-ref-format", f"refs/tags/{value}"]
        result = self._run(self.git, argv, self.main_root)
        if result.returncode != 0:
            raise WorkshopError(
                f"Invalid {kind} name: {value}",
                code=f"invalid_{kind}_name",
            )
        return value

    def _validate_remote(self, remote: str) -> str:
        if not _REMOTE_PATTERN.fullmatch(remote) or remote.startswith("-"):
            raise WorkshopError(
                f"Invalid Git remote name: {remote}",
                code="invalid_remote_name",
            )
        return remote

    def _resolve_existing_path(self, path: Path) -> Path:
        if not path.is_absolute():
            path = self.repository / path
        self._assert_safe_path(path)
        return path.resolve(strict=False)

    def _assert_beneath_root(self, path: Path) -> None:
        if not self._is_beneath(path, self.worktrees_root):
            raise WorkshopError(
                f"Path is outside the configured worktrees root: {path}",
                code="unsafe_path",
            )

    def _assert_safe_path(self, path: Path) -> None:
        absolute = path if path.is_absolute() else self.repository / path
        anchor = Path(absolute.anchor)
        if not anchor or absolute == anchor:
            raise WorkshopError(
                f"Filesystem roots are not accepted: {absolute}",
                code="unsafe_path",
            )
        current = anchor
        for component in absolute.parts[1:]:
            current /= component
            if current.is_symlink():
                raise WorkshopError(
                    f"Symlink traversal is not accepted: {current}",
                    code="unsafe_path",
                )

    @staticmethod
    def _same_path(first: Path, second: Path) -> bool:
        return WorktreeManager._path_key(first) == WorktreeManager._path_key(second)

    @staticmethod
    def _path_key(path: Path) -> str:
        return os.path.normcase(os.path.normpath(str(path.resolve(strict=False))))

    @classmethod
    def _is_beneath(cls, path: Path, parent: Path) -> bool:
        path_key = os.path.normcase(os.path.normpath(str(path.resolve(strict=False))))
        parent_key = os.path.normcase(
            os.path.normpath(str(parent.resolve(strict=False)))
        )
        try:
            common = os.path.commonpath([path_key, parent_key])
        except ValueError:
            return False
        return common == parent_key

    @classmethod
    def _is_within(cls, child: Path, parent: Path) -> bool:
        return cls._is_beneath(child, parent)

    @staticmethod
    def _planned(
        operation: str,
        commands: list[dict[str, Any]],
    ) -> dict[str, Any]:
        return {
            "status": "planned",
            "operation": operation,
            "read_only": True,
            "applied": False,
            "commands": commands,
        }

    @staticmethod
    def _plan_sha256(plan: dict[str, Any]) -> str:
        payload = (
            json.dumps(
                plan,
                indent=2,
                sort_keys=True,
                allow_nan=False,
            )
            + "\n"
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    @classmethod
    def _verify_expected_plan(
        cls,
        plan: dict[str, Any],
        expected_plan_sha256: str | None,
    ) -> None:
        if expected_plan_sha256 is None:
            return
        if not re.fullmatch(r"[0-9a-fA-F]{64}", expected_plan_sha256):
            raise WorkshopError(
                "Expected plan SHA-256 must contain 64 hexadecimal characters.",
                code="invalid_plan_sha256",
            )
        actual = cls._plan_sha256(plan)
        expected = expected_plan_sha256.lower()
        if actual != expected:
            raise WorkshopError(
                "The current worktree plan changed after review; review the "
                "new plan before applying.",
                code="worktree_plan_changed",
                details={
                    "expected_sha256": expected,
                    "actual_sha256": actual,
                },
            )

    @staticmethod
    def _applied(
        operation: str,
        commands: list[dict[str, Any]],
    ) -> dict[str, Any]:
        return {
            "status": "applied",
            "operation": operation,
            "read_only": False,
            "applied": True,
            "commands": commands,
        }

    @staticmethod
    def _command_plan(
        executable: Path,
        argv: list[str],
        cwd: Path,
        *,
        mutates: bool,
    ) -> dict[str, Any]:
        return {
            "action": "command",
            "argv": [str(executable), *argv],
            "cwd": str(cwd),
            "mutates": mutates,
        }

    def _run_checked(
        self,
        executable: Path,
        argv: list[str],
        cwd: Path,
    ) -> subprocess.CompletedProcess[str]:
        result = self._run(executable, argv, cwd)
        if result.returncode != 0:
            raise self._command_error(result)
        return result

    def _run(
        self,
        executable: Path,
        argv: list[str],
        cwd: Path,
    ) -> subprocess.CompletedProcess[str]:
        command = [str(executable), *argv]
        environment = os.environ.copy()
        environment.update(
            {
                "GIT_PAGER": "cat",
                "GH_PAGER": "cat",
                "PAGER": "cat",
                "GIT_TERMINAL_PROMPT": "0",
                "GIT_OPTIONAL_LOCKS": "0",
                "GH_PROMPT_DISABLED": "1",
                "LC_ALL": "C",
            }
        )
        try:
            return subprocess.run(
                command,
                cwd=cwd,
                env=environment,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="surrogateescape",
                shell=False,
                check=False,
                timeout=120,
            )
        except subprocess.TimeoutExpired as exc:
            raise WorkshopError(
                f"Command timed out after 120 seconds: {command[0]}",
                code="command_timeout",
                details={"command": command},
            ) from exc
        except FileNotFoundError as exc:
            raise WorkshopError(
                f"Executable is unavailable: {executable}",
                code="missing_tool",
            ) from exc

    @staticmethod
    def _command_error(
        result: subprocess.CompletedProcess[str],
    ) -> WorkshopError:
        message = result.stderr.strip() or result.stdout.strip()
        return WorkshopError(
            f"Command failed with exit code {result.returncode}: {message}",
            code="command_failed",
            details={
                "command": result.args,
                "returncode": result.returncode,
            },
        )

    @staticmethod
    def _resolve_executable(value: Path | None, name: str) -> Path:
        if value is not None:
            path = value.expanduser()
            if not path.is_absolute():
                located = shutil.which(str(path))
                if located is None:
                    raise WorkshopError(
                        f"Required executable is unavailable: {value}",
                        code="missing_tool",
                    )
                path = Path(located)
        else:
            located = shutil.which(name)
            if located is None:
                raise WorkshopError(
                    f"Required executable is unavailable: {name}",
                    code="missing_tool",
                )
            path = Path(located)
        resolved = path.resolve()
        if not resolved.is_file():
            raise WorkshopError(
                f"Required executable is not a file: {resolved}",
                code="missing_tool",
            )
        return resolved
