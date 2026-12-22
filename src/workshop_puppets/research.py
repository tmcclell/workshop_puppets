from typing import Any
from urllib.parse import urlparse

from workshop_puppets.errors import WorkshopError

ALLOWED_RESEARCH_HOSTS = {"docs.github.com", "learn.microsoft.com"}


def public_source_metadata(capture: dict[str, Any]) -> dict[str, Any]:
    """Copy allowlisted metadata while treating captured page text as data."""
    allowed_fields = (
        "id",
        "title",
        "url",
        "updated_at",
        "retrieved_at",
        "confidence",
    )
    result = {field: capture.get(field) for field in allowed_fields}
    try:
        host = urlparse(str(result["url"])).hostname
    except ValueError as exc:
        raise WorkshopError(
            "Research source URL is invalid.",
            code="invalid_research_source",
        ) from exc
    if host not in ALLOWED_RESEARCH_HOSTS:
        raise WorkshopError(
            f"Research host {host!r} is not allowlisted.",
            code="research_host_not_allowed",
            details={"host": host, "allowed": sorted(ALLOWED_RESEARCH_HOSTS)},
        )
    missing = [field for field in allowed_fields if result[field] is None]
    if "updated_at" in missing and "updated_at" in capture:
        missing.remove("updated_at")
    if missing:
        raise WorkshopError(
            "Research source metadata is incomplete.",
            code="invalid_research_source",
            details={"missing": missing},
        )
    return result


def inspect_topic_map(topic_map: dict[str, Any]) -> dict[str, Any]:
    sources = {source["id"]: source for source in topic_map["sources"]}
    topics = topic_map["topics"]
    topic_references: set[str] = set()
    for topic in topics:
        missing = sorted(set(topic["source_ids"]) - set(sources))
        if missing:
            raise WorkshopError(
                f"Topic {topic['id']} cites an unknown source.",
                code="missing_source",
                details={"topic_id": topic["id"], "source_ids": missing},
            )
        topic_references.update(topic["source_ids"])
    return {
        "topic_count": len(topics),
        "source_count": len(sources),
        "referenced_source_count": len(topic_references),
        "unreferenced_source_ids": sorted(set(sources) - topic_references),
        "review_status": topic_map["review"]["status"],
        "owner_decision_id": topic_map["review"]["decision_id"],
    }
