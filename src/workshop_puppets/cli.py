import argparse
import json
import sys
from pathlib import Path
from typing import Any
from uuid import uuid4

from workshop_puppets.approval import (
    approval_template,
    sign_approval_template,
    verify_approval,
)
from workshop_puppets.config import load_operator_config, path_fingerprint
from workshop_puppets.cost import load_usage_ledger, summarize_usage
from workshop_puppets.errors import WorkshopError
from workshop_puppets.jsonio import read_json, sha256_file, write_json_atomic
from workshop_puppets.repository import (
    load_project_beat,
    validate_evidence_maps,
    validate_handoffs,
    validate_repository,
)
from workshop_puppets.research import inspect_topic_map
from workshop_puppets.runner import Runner
from workshop_puppets.validation import validate_document, validate_json_file
from workshop_puppets.worktrees import WorktreeManager


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="workshop-puppets",
        description="Validate and run source-controlled workshop fixtures.",
    )

    commands = parser.add_subparsers(dest="command", required=True)

    validate = commands.add_parser(
        "validate",
        help="Validate all project, beat, topic-map, and handoff records.",
    )
    validate.add_argument(
        "--project",
        type=Path,
        help="Validate one project record instead of every project.",
    )

    plan = commands.add_parser(
        "plan",
        help="Produce a read-only execution plan without creating state.",
    )
    _add_project_arguments(plan)

    run = commands.add_parser(
        "run",
        help="Run an approved, local fixture pipeline.",
    )
    _add_project_arguments(run)
    _add_run_authorization_arguments(run)
    run.add_argument(
        "--simulate-failure",
        choices=["validate", "prepare", "trace", "package", "verify", "report"],
        help="Fail once at the selected stage, then require resume.",
    )
    run.add_argument(
        "--reuse-from",
        dest="reuse_from_run_id",
        help="Reuse verified outputs from an unchanged completed run.",
    )

    resume = commands.add_parser(
        "resume",
        help="Resume an unchanged failed run without repeating completed stages.",
    )
    _add_project_arguments(resume)
    _add_run_authorization_arguments(resume)
    resume.add_argument("--run-id", required=True)

    check_approval = commands.add_parser(
        "check-approval",
        help="Verify an approval without consuming or executing it.",
    )
    _add_project_arguments(check_approval)
    _add_run_authorization_arguments(check_approval)
    check_approval.add_argument(
        "--reuse-from",
        dest="reuse_from_run_id",
        help="Check a reuse approval bound to a completed run.",
    )

    template = commands.add_parser(
        "approval-template",
        help="Print an unsigned, version- and hash-bound approval template.",
    )
    _add_project_arguments(template)
    template.add_argument("--signer-id", required=True)
    template.add_argument("--expires-minutes", type=int, default=60)
    template.add_argument(
        "--reuse-from",
        dest="reuse_from_run_id",
        help="Approve a reuse action from a completed run.",
    )

    sign = commands.add_parser(
        "sign-approval",
        help="Owner-only helper for signing an approval template with SSH.",
    )
    sign.add_argument("unsigned", type=Path)
    sign.add_argument("--private-key", type=Path, required=True)
    sign.add_argument("--output", type=Path, required=True)

    research = commands.add_parser(
        "check-topic-map",
        help="Validate the cited topic map referenced by a beat.",
    )
    _add_project_arguments(research)

    cost = commands.add_parser(
        "cost-summary",
        help="Summarize a sanitized JSONL usage ledger and forecast.",
    )
    cost.add_argument("ledger", type=Path)
    cost.add_argument("--finished-minutes", type=float, default=0)
    cost.add_argument("--remaining-minutes", type=float, required=True)

    worktree = commands.add_parser(
        "worktree",
        help="Plan and safely manage local Git worktrees.",
    )
    worktree_commands = worktree.add_subparsers(
        dest="worktree_command",
        required=True,
    )

    worktree_list = worktree_commands.add_parser(
        "list",
        help="List registered worktrees and orphan candidates.",
    )
    _add_worktree_root_argument(worktree_list)

    worktree_create = worktree_commands.add_parser(
        "create",
        help="Create a new registered worktree from an existing branch.",
    )
    worktree_create.add_argument("name")
    worktree_create.add_argument("--branch", required=True)
    worktree_create.add_argument("--base", default="main")
    worktree_create.add_argument("--remote", default="origin")
    worktree_create.add_argument("--update-base", action="store_true")
    _add_worktree_apply_arguments(worktree_create)

    worktree_open = worktree_commands.add_parser(
        "open",
        help="Open a registered worktree in VS Code.",
    )
    worktree_open.add_argument("worktree")
    _add_worktree_apply_arguments(worktree_open)

    worktree_complete = worktree_commands.add_parser(
        "complete",
        help="Verify a clean, pushed, merged, and successful PR state.",
    )
    worktree_complete.add_argument("worktree")
    worktree_complete.add_argument("--archive-tag")
    worktree_complete.add_argument("--remote", default="origin")
    _add_worktree_root_argument(worktree_complete)

    worktree_archive = worktree_commands.add_parser(
        "archive",
        help="Create an annotated tag at a verified merged commit.",
    )
    worktree_archive.add_argument("worktree")
    worktree_archive.add_argument("--archive-tag", required=True)
    worktree_archive.add_argument("--remote", default="origin")
    worktree_archive.add_argument("--push-tag", action="store_true")
    _add_worktree_apply_arguments(worktree_archive)

    worktree_remove = worktree_commands.add_parser(
        "remove",
        help="Remove a verified clean, merged, archived worktree.",
    )
    worktree_remove.add_argument("worktree")
    worktree_remove.add_argument("--archive-tag")
    worktree_remove.add_argument("--remote", default="origin")
    worktree_remove.add_argument("--delete-branch", action="store_true")
    worktree_remove.add_argument("--allow-dirty", action="store_true")
    worktree_remove.add_argument("--allow-unmerged", action="store_true")
    worktree_remove.add_argument("--allow-unarchived", action="store_true")
    _add_worktree_apply_arguments(worktree_remove)

    worktree_prune = worktree_commands.add_parser(
        "prune",
        help="Prune stale Git metadata and optionally remove empty orphans.",
    )
    worktree_prune.add_argument("--remove-empty-orphans", action="store_true")
    _add_worktree_apply_arguments(worktree_prune)

    return parser


def _add_worktree_root_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--worktrees-root",
        type=Path,
        help="Configured root for linked worktrees; relative to the main repository.",
    )


def _add_worktree_apply_arguments(parser: argparse.ArgumentParser) -> None:
    _add_worktree_root_argument(parser)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Execute the displayed command plan; dry-run is the default.",
    )
    parser.add_argument(
        "--expected-plan-sha256",
        help="Require the current dry-run output to match this reviewed plan.",
    )


def _add_project_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--project",
        type=Path,
        default=Path("projects/purrmission-to-proceed/project.json"),
    )
    parser.add_argument("--beat-id")


def _add_run_authorization_arguments(
    parser: argparse.ArgumentParser,
) -> None:
    parser.add_argument("--approval", type=Path, required=True)


def _path(root: Path, value: Path) -> Path:
    return value if value.is_absolute() else root / value


def _operator_context(
    root: Path,
):
    return load_operator_config(root)


def _print(value: dict[str, Any]) -> None:
    json.dump(value, sys.stdout, indent=2, sort_keys=True, allow_nan=False)
    sys.stdout.write("\n")


def _run_command(root: Path, arguments: argparse.Namespace) -> dict[str, Any]:
    if arguments.command == "worktree":
        manager = WorktreeManager(root, worktrees_root=arguments.worktrees_root)
        if arguments.worktree_command == "list":
            return manager.list()
        if arguments.worktree_command == "create":
            return manager.create(
                arguments.name,
                branch=arguments.branch,
                base=arguments.base,
                remote=arguments.remote,
                update_base=arguments.update_base,
                apply=arguments.apply,
                expected_plan_sha256=arguments.expected_plan_sha256,
            )
        if arguments.worktree_command == "open":
            return manager.open(
                arguments.worktree,
                apply=arguments.apply,
                expected_plan_sha256=arguments.expected_plan_sha256,
            )
        if arguments.worktree_command == "complete":
            return manager.complete(
                arguments.worktree,
                archive_tag=arguments.archive_tag,
                remote=arguments.remote,
            )
        if arguments.worktree_command == "archive":
            return manager.archive(
                arguments.worktree,
                arguments.archive_tag,
                remote=arguments.remote,
                push_tag=arguments.push_tag,
                apply=arguments.apply,
                expected_plan_sha256=arguments.expected_plan_sha256,
            )
        if arguments.worktree_command == "remove":
            return manager.remove(
                arguments.worktree,
                archive_tag=arguments.archive_tag,
                remote=arguments.remote,
                delete_branch=arguments.delete_branch,
                allow_dirty=arguments.allow_dirty,
                allow_unmerged=arguments.allow_unmerged,
                allow_unarchived=arguments.allow_unarchived,
                apply=arguments.apply,
                expected_plan_sha256=arguments.expected_plan_sha256,
            )
        if arguments.worktree_command == "prune":
            return manager.prune(
                remove_empty_orphans=arguments.remove_empty_orphans,
                apply=arguments.apply,
                expected_plan_sha256=arguments.expected_plan_sha256,
            )
        raise WorkshopError(
            f"Unsupported worktree command: {arguments.worktree_command}",
            code="invalid_command",
        )
    if arguments.command == "validate":
        if arguments.project:
            project_path = _path(root, arguments.project)
            project = validate_json_file(
                root,
                project_path,
                "project.schema.json",
            )
            loaded = [
                load_project_beat(
                    root,
                    project_path,
                    beat_id=beat_id,
                )
                for beat_id in project["active_beat_ids"]
            ]
            handoffs = validate_handoffs(root)
            evidence_maps = validate_evidence_maps(root)
            return {
                "status": "valid",
                "projects": len(loaded),
                "active_beats": len(loaded),
                "handoffs": len(handoffs),
                "gh600_objectives": sum(
                    len(record["objectives"]) for record in evidence_maps
                ),
                "records": [
                    {
                        "project_id": item.project["id"],
                        "beat_id": item.beat["id"],
                    }
                    for item in loaded
                ],
            }
        loaded = validate_repository(root)
        handoffs = validate_handoffs(root)
        evidence_maps = validate_evidence_maps(root)
        return {
            "status": "valid",
            "projects": len({item.project["id"] for item in loaded}),
            "active_beats": len(loaded),
            "handoffs": len(handoffs),
            "gh600_objectives": sum(
                len(record["objectives"]) for record in evidence_maps
            ),
            "records": [
                {
                    "project_id": item.project["id"],
                    "beat_id": item.beat["id"],
                }
                for item in loaded
            ],
        }
    if arguments.command == "plan":
        return Runner(root).plan(
            _path(root, arguments.project),
            beat_id=arguments.beat_id,
        )
    if arguments.command in {"run", "resume"}:
        operator = _operator_context(root)
        runner = Runner(root)
        common = {
            "beat_id": arguments.beat_id,
            "approval_path": _path(root, arguments.approval),
            "trust_store_path": operator["trust_store_path_value"],
            "state_dir": operator["state_root_path"],
            "audit_dir": operator["audit_root_path"],
            "revocations_path": operator["revocations_path_value"],
            "state_namespace": operator["state_namespace"],
            "openssh_path": operator["openssh_path_value"],
        }
        if arguments.command == "run":
            return runner.start(
                _path(root, arguments.project),
                simulate_failure=arguments.simulate_failure,
                reuse_from_run_id=arguments.reuse_from_run_id,
                **common,
            )
        return runner.resume(
            _path(root, arguments.project),
            run_id=arguments.run_id,
            **common,
        )
    if arguments.command == "check-approval":
        operator = _operator_context(root)
        approval_context = Runner(root).approval_inputs(
            _path(root, arguments.project),
            beat_id=arguments.beat_id,
            state_dir=operator["state_root_path"],
            audit_dir=operator["audit_root_path"],
            reuse_from_run_id=arguments.reuse_from_run_id,
        )
        approval = verify_approval(
            root,
            _path(root, arguments.approval),
            operator["trust_store_path_value"],
            repository=approval_context["project"].repository_id,
            project_id=approval_context["project"].project["id"],
            beat_id=approval_context["project"].beat["id"],
            action=approval_context["action"],
            expected_inputs=approval_context["inputs"],
            expected_write_scope=["runner-state"],
            run_id=str(uuid4()),
            receipts_dir=operator["audit_root_path"] / "approvals",
            revocations_path=operator["revocations_path_value"],
            state_namespace=operator["state_namespace"],
            state_root=operator["state_root_path"],
            audit_root=operator["audit_root_path"],
            openssh_path=operator["openssh_path_value"],
            consume=False,
        )
        return {
            "status": "valid-not-consumed",
            "request_id": approval.request_id,
            "max_attempts": approval.max_attempts,
        }
    if arguments.command == "check-topic-map":
        loaded = load_project_beat(
            root,
            _path(root, arguments.project),
            beat_id=arguments.beat_id,
        )
        topic_map_inputs = [
            item for item in loaded.beat["inputs"] if item["kind"] == "topic-map"
        ]
        if len(topic_map_inputs) != 1:
            raise WorkshopError(
                "Beat must reference exactly one topic map.",
                code="invalid_topic_map",
            )
        topic_map = validate_json_file(
            root,
            _path(root, Path(topic_map_inputs[0]["path"])),
            "topic-map.schema.json",
        )
        return inspect_topic_map(topic_map)
    if arguments.command == "approval-template":
        operator = _operator_context(root)
        runner = Runner(root)
        approval_context = runner.approval_inputs(
            _path(root, arguments.project),
            beat_id=arguments.beat_id,
            state_dir=operator["state_root_path"],
            audit_dir=operator["audit_root_path"],
            reuse_from_run_id=arguments.reuse_from_run_id,
        )
        return approval_template(
            repository=approval_context["project"].repository_id,
            project_id=approval_context["project"].project["id"],
            beat_id=approval_context["project"].beat["id"],
            signer_id=arguments.signer_id,
            inputs=approval_context["inputs"],
            expires_minutes=arguments.expires_minutes,
            action=approval_context["action"],
            state_namespace=operator["state_namespace"],
            state_root_digest_sha256=path_fingerprint(operator["state_root_path"]),
            revocation_path_digest_sha256=path_fingerprint(
                operator["revocations_path_value"]
            ),
            trust_store_digest_sha256=sha256_file(operator["trust_store_path_value"]),
            trust_store_path_digest_sha256=path_fingerprint(
                operator["trust_store_path_value"]
            ),
            audit_root_digest_sha256=path_fingerprint(operator["audit_root_path"]),
            openssh_path_digest_sha256=path_fingerprint(operator["openssh_path_value"]),
            openssh_digest_sha256=sha256_file(operator["openssh_path_value"]),
        )
    if arguments.command == "sign-approval":
        operator = _operator_context(root)
        private_key = _path(root, arguments.private_key)
        try:
            private_key.resolve().relative_to(root)
        except ValueError:
            pass
        else:
            raise WorkshopError(
                "Owner signing keys must be kept outside the repository.",
                code="unsafe_private_key",
            )
        envelope = sign_approval_template(
            read_json(_path(root, arguments.unsigned)),
            private_key,
            operator["openssh_path_value"],
        )
        validate_document(
            root,
            envelope,
            "approval.schema.json",
            source=str(arguments.output),
        )
        write_json_atomic(_path(root, arguments.output), envelope)
        return {
            "status": "signed",
            "request_id": envelope["approval"]["request_id"],
            "output": str(arguments.output),
        }
    if arguments.command == "cost-summary":
        records = load_usage_ledger(root, _path(root, arguments.ledger))
        return summarize_usage(
            records,
            finished_minutes=arguments.finished_minutes,
            remaining_minutes=arguments.remaining_minutes,
        )
    raise WorkshopError(
        f"Unsupported command: {arguments.command}",
        code="invalid_command",
    )


def main(argv: list[str] | None = None) -> int:
    arguments = _parser().parse_args(argv)
    root = Path(__file__).resolve().parents[2]
    try:
        result = _run_command(root, arguments)
    except WorkshopError as exc:
        json.dump(
            exc.as_dict(),
            sys.stderr,
            indent=2,
            sort_keys=True,
            allow_nan=False,
        )
        sys.stderr.write("\n")
        return 2
    except OSError as exc:
        failure = WorkshopError(
            f"Local I/O operation failed: {exc}",
            code="local_io_failure",
        )
        json.dump(
            failure.as_dict(),
            sys.stderr,
            indent=2,
            sort_keys=True,
            allow_nan=False,
        )
        sys.stderr.write("\n")
        return 2
    _print(result)
    if result.get("status") in {"blocked", "failed"}:
        return 1
    return 0
