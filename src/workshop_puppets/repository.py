from dataclasses import dataclass
from pathlib import Path
from typing import Any

from workshop_puppets.errors import WorkshopError
from workshop_puppets.jsonio import (
    read_json,
    resolve_repository_entry,
    resolve_repository_path,
    sha256_file,
)
from workshop_puppets.research import inspect_topic_map
from workshop_puppets.safety import require_no_symlink, require_public_safe
from workshop_puppets.validation import validate_json_file

STAGE_ORDER = ("validate", "prepare", "trace", "package", "verify", "report")


@dataclass(frozen=True)
class ProjectBeat:
    root: Path
    project_path: Path
    project: dict[str, Any]
    beat_path: Path
    beat: dict[str, Any]

    @property
    def project_relative_path(self) -> str:
        return self.project_path.relative_to(self.root).as_posix()

    @property
    def beat_relative_path(self) -> str:
        return self.beat_path.relative_to(self.root).as_posix()

    @property
    def repository_id(self) -> str:
        repository = self.project["repository"]
        return f"{repository['owner']}/{repository['name']}"

    def verified_inputs(self) -> list[tuple[str, Path, str]]:
        verified: list[tuple[str, Path, str]] = []
        for item in self.beat["inputs"]:
            path = resolve_repository_path(
                self.root,
                item["path"],
                purpose=f"beat input {item['id']}",
            )
            require_no_symlink(path)
            digest = sha256_file(path)
            if digest != item["sha256"]:
                raise WorkshopError(
                    f"Input hash changed for {item['path']}.",
                    code="stale_input",
                    details={
                        "path": item["path"],
                        "expected_sha256": item["sha256"],
                        "actual_sha256": digest,
                    },
                )
            verified.append((item["path"], path, digest))
        return verified

    def approval_inputs(self) -> list[dict[str, str]]:
        items = [
            {
                "path": self.project_relative_path,
                "sha256": sha256_file(self.project_path),
            },
            {
                "path": self.beat_relative_path,
                "sha256": sha256_file(self.beat_path),
            },
        ]
        items.extend(
            {"path": relative, "sha256": digest}
            for relative, _path, digest in self.verified_inputs()
        )
        versioned_paths = [
            self.root / "pyproject.toml",
            self.root / "uv.lock",
            *sorted((self.root / "schemas").glob("*.schema.json")),
            *sorted((self.root / "src" / "workshop_puppets").glob("*.py")),
            *sorted((self.root / "tools").glob("*.py")),
        ]
        existing_paths = set(item["path"] for item in items)
        for path in versioned_paths:
            relative = path.relative_to(self.root).as_posix()
            if relative in existing_paths:
                continue
            items.append({"path": relative, "sha256": sha256_file(path)})
        return sorted(items, key=lambda item: item["path"])


def _check_unique(values: list[Any], field: str) -> None:
    if len(values) != len(set(values)):
        raise WorkshopError(
            f"{field} contains duplicate sequence values.",
            code="semantic_validation_failed",
            details={"field": field, "values": values},
        )


def _validate_beat_semantics(loaded: ProjectBeat) -> None:
    project = loaded.project
    beat = loaded.beat
    if beat["project_id"] != project["id"]:
        raise WorkshopError(
            f"Beat {beat['id']} does not belong to project {project['id']}.",
            code="semantic_validation_failed",
        )
    if beat["id"] not in project["active_beat_ids"]:
        raise WorkshopError(
            f"Beat {beat['id']} is not active in project {project['id']}.",
            code="semantic_validation_failed",
        )
    if beat["order"] > project["planned_beat_count"]:
        raise WorkshopError(
            f"Beat order {beat['order']} exceeds the planned beat count.",
            code="semantic_validation_failed",
        )
    if project["owner_acceptance"]["status"] == "accepted" and (
        project["owner_acceptance"]["approver"] is None
        or project["owner_acceptance"]["decision_id"] is None
    ):
        raise WorkshopError(
            f"Accepted project {project['id']} lacks owner evidence.",
            code="missing_acceptance_decision",
        )
    expected_audiences = set(project["audiences"])
    beat_audiences = {
        audience_path["audience"] for audience_path in beat["audience_paths"]
    }
    if beat_audiences != expected_audiences:
        raise WorkshopError(
            "Beat audience paths must cover the project audiences exactly.",
            code="semantic_validation_failed",
            details={
                "missing": sorted(expected_audiences - beat_audiences),
                "unexpected": sorted(beat_audiences - expected_audiences),
            },
        )
    _check_unique(
        [entry["sequence"] for entry in beat["narration"]],
        "narration sequence",
    )
    _check_unique(
        [entry["sequence"] for entry in beat["visuals"]],
        "visual sequence",
    )
    option_ids = {option["id"] for option in beat["learner_decision"]["options"]}
    if beat["learner_decision"]["safe_option"] not in option_ids:
        raise WorkshopError(
            "The safe learner-decision option is not an available option.",
            code="semantic_validation_failed",
        )
    _check_unique(
        [item["id"] for item in beat["claims"]],
        "claim ID",
    )
    _check_unique(
        [item["id"] for item in beat["inputs"]],
        "beat input ID",
    )
    _check_unique(
        [item["path"] for item in beat["inputs"]],
        "beat input path",
    )
    if (
        beat["acceptance"]["status"] == "accepted"
        and beat["acceptance"]["owner_decision_id"] is None
    ):
        raise WorkshopError(
            "Accepted beat records require an owner decision ID.",
            code="missing_acceptance_decision",
        )
    if list(beat["stages"]) != list(STAGE_ORDER):
        raise WorkshopError(
            "Beat must contain the complete pipeline in canonical stage order.",
            code="semantic_validation_failed",
        )
    require_public_safe(
        [
            (loaded.project_relative_path, project),
            (loaded.beat_relative_path, beat),
        ]
    )
    verified_inputs = loaded.verified_inputs()
    input_documents: list[tuple[str, Any]] = []
    for relative, path, _digest in verified_inputs:
        if path.suffix.lower() == ".json":
            input_documents.append((relative, read_json(path)))
    require_public_safe(input_documents)

    topic_maps: list[tuple[str, dict[str, Any]]] = []
    for relative, path, _digest in verified_inputs:
        if any(
            item["kind"] == "topic-map" and item["path"] == relative
            for item in beat["inputs"]
        ):
            topic_map = validate_json_file(loaded.root, path, "topic-map.schema.json")
            topic_maps.append((relative, topic_map))
        if any(
            item["kind"] == "fixture" and item["path"] == relative
            for item in beat["inputs"]
        ):
            validate_json_file(
                loaded.root,
                path,
                "trace-fixture.schema.json",
            )
        if any(
            item["kind"] == "provenance" and item["path"] == relative
            for item in beat["inputs"]
        ):
            validate_json_file(
                loaded.root,
                path,
                "provenance-record.schema.json",
            )
    source_ids: set[str] = set()
    for source_path, topic_map in topic_maps:
        if topic_map["project_id"] != project["id"]:
            raise WorkshopError(
                f"Topic map {source_path} belongs to another project.",
                code="semantic_validation_failed",
            )
        if topic_map["beat_id"] != beat["id"]:
            raise WorkshopError(
                f"Topic map {source_path} belongs to another beat.",
                code="semantic_validation_failed",
            )
        _check_unique(
            [source["id"] for source in topic_map["sources"]],
            f"{source_path} source ID",
        )
        _check_unique(
            [topic["id"] for topic in topic_map["topics"]],
            f"{source_path} topic ID",
        )
        if topic_map["review"]["status"] == "accepted" and (
            topic_map["review"]["reviewer"] is None
            or topic_map["review"]["decision_id"] is None
        ):
            raise WorkshopError(
                f"Accepted topic map {source_path} lacks review evidence.",
                code="missing_acceptance_decision",
            )
        inspect_topic_map(topic_map)
        source_ids.update(source["id"] for source in topic_map["sources"])
    if beat["claims"]:
        missing = sorted(
            {
                source_id
                for claim in beat["claims"]
                for source_id in claim["source_ids"]
                if source_id not in source_ids
            }
        )
        if missing:
            raise WorkshopError(
                "Beat claims cite sources absent from the beat topic map.",
                code="missing_source",
                details={"source_ids": missing},
            )


def load_project_beat(
    root: Path,
    project_path: Path,
    *,
    beat_id: str | None = None,
) -> ProjectBeat:
    resolved_root = root.resolve()
    resolved_project = resolve_repository_entry(
        resolved_root,
        project_path,
        purpose="project record",
    )
    project = validate_json_file(
        resolved_root,
        resolved_project,
        "project.schema.json",
    )
    if len(project["beat_files"]) == 0:
        raise WorkshopError(
            "Project has no active beat files.",
            code="semantic_validation_failed",
        )
    selected_paths = [
        resolve_repository_path(
            resolved_root,
            relative,
            purpose="project beat file",
        )
        for relative in project["beat_files"]
    ]
    if len(project["active_beat_ids"]) != len(selected_paths):
        raise WorkshopError(
            "Project active beat IDs and beat files must have equal counts.",
            code="semantic_validation_failed",
        )
    selected: list[dict[str, Any]] = []
    for path in selected_paths:
        beat = validate_json_file(resolved_root, path, "beat.schema.json")
        selected.append(beat)
    beats_by_id = {beat["id"]: beat for beat in selected}
    if len(beats_by_id) != len(selected):
        raise WorkshopError(
            "Project contains duplicate beat IDs.",
            code="semantic_validation_failed",
        )
    if set(beats_by_id) != set(project["active_beat_ids"]):
        raise WorkshopError(
            "Project active beat IDs do not match its beat files.",
            code="semantic_validation_failed",
            details={
                "active_beat_ids": project["active_beat_ids"],
                "beat_file_ids": sorted(beats_by_id),
            },
        )
    selected_id = beat_id or project["active_beat_ids"][0]
    if selected_id not in beats_by_id:
        raise WorkshopError(
            f"Project does not contain beat {selected_id}.",
            code="beat_not_found",
            details={"beat_id": selected_id},
        )
    index = selected_paths.index(
        next(
            path
            for path, beat in zip(selected_paths, selected, strict=True)
            if beat["id"] == selected_id
        )
    )
    loaded = ProjectBeat(
        root=resolved_root,
        project_path=resolved_project,
        project=project,
        beat_path=selected_paths[index],
        beat=selected[index],
    )
    _validate_beat_semantics(loaded)
    return loaded


def validate_repository(root: Path) -> list[ProjectBeat]:
    projects_dir = (root / "projects").resolve()
    project_paths = sorted(projects_dir.glob("*/project.json"))
    if not project_paths:
        raise WorkshopError(
            f"No project records found under {projects_dir}.",
            code="project_not_found",
        )
    loaded: list[ProjectBeat] = []
    for project_path in project_paths:
        project = validate_json_file(
            root,
            project_path,
            "project.schema.json",
        )
        for beat_id in project["active_beat_ids"]:
            loaded.append(load_project_beat(root, project_path, beat_id=beat_id))
    return loaded


def validate_handoffs(root: Path) -> list[dict[str, Any]]:
    handoffs: list[dict[str, Any]] = []
    for path in sorted((root / "docs" / "agent-handoffs").glob("*.json")):
        handoff = validate_json_file(root, path, "handoff.schema.json")
        relative_path = path.relative_to(root).as_posix()
        require_public_safe([(relative_path, handoff)])
        for item in handoff["inputs"]:
            input_path = resolve_repository_path(
                root,
                item["path"],
                purpose=f"handoff input {relative_path}",
            )
            require_no_symlink(input_path)
            digest = sha256_file(input_path)
            if digest != item["sha256"]:
                raise WorkshopError(
                    f"Handoff input hash changed for {item['path']}.",
                    code="stale_handoff_input",
                    details={
                        "handoff": relative_path,
                        "path": item["path"],
                        "expected_sha256": item["sha256"],
                        "actual_sha256": digest,
                    },
                )
        for scope in handoff["repository_scope"]:
            resolve_repository_path(
                root,
                scope,
                purpose=f"handoff scope {relative_path}",
            )
        handoffs.append(handoff)
    return handoffs


def validate_evidence_maps(root: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for path in sorted((root / "projects").glob("*/gh-600-evidence.json")):
        record = validate_json_file(
            root,
            path,
            "gh600-evidence.schema.json",
        )
        require_public_safe([(path.relative_to(root).as_posix(), record)])
        domain_ids = {domain["id"] for domain in record["domains"]}
        if domain_ids != {f"D{index}" for index in range(1, 7)}:
            raise WorkshopError(
                "GH-600 evidence map must contain D1 through D6 exactly once.",
                code="semantic_validation_failed",
                details={"domain_ids": sorted(domain_ids)},
            )
        objective_ids = [objective["id"] for objective in record["objectives"]]
        if len(objective_ids) != len(set(objective_ids)):
            raise WorkshopError(
                "GH-600 evidence map contains duplicate objective IDs.",
                code="semantic_validation_failed",
                details={"path": str(path)},
            )
        for objective in record["objectives"]:
            if objective["domain_id"] not in domain_ids:
                raise WorkshopError(
                    f"Objective {objective['id']} has an unknown domain.",
                    code="semantic_validation_failed",
                )
            if not objective["id"].startswith(f"{objective['domain_id']}."):
                raise WorkshopError(
                    f"Objective {objective['id']} does not match its domain.",
                    code="semantic_validation_failed",
                )
            if objective["status"] == "accepted" and (
                objective["owner_decision_id"] is None
                or objective["observed_result"] is None
            ):
                raise WorkshopError(
                    f"Accepted objective {objective['id']} lacks owner evidence.",
                    code="missing_acceptance_decision",
                )
        for domain in record["domains"]:
            if domain["status"] == "accepted":
                if domain["owner_decision_id"] is None:
                    raise WorkshopError(
                        f"Accepted domain {domain['id']} lacks owner evidence.",
                        code="missing_acceptance_decision",
                    )
                mapped_objectives = [
                    objective
                    for objective in record["objectives"]
                    if objective["domain_id"] == domain["id"]
                ]
                if not mapped_objectives or any(
                    objective["status"] != "accepted"
                    for objective in mapped_objectives
                ):
                    raise WorkshopError(
                        f"Accepted domain {domain['id']} requires mapped accepted objectives.",
                        code="semantic_validation_failed",
                    )
        records.append(record)
    return records
