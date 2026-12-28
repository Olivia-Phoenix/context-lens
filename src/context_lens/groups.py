"""Display groups for OpenCode context buckets."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class GroupDef:
    id: str
    label: str
    color: str
    buckets: tuple[str, ...]


GROUPS: tuple[GroupDef, ...] = (
    GroupDef(
        "tools",
        "Tool results",
        "#f2a33a",
        ("codemode", "files", "shell", "agents", "media"),
    ),
    GroupDef(
        "instructions",
        "Instruction files",
        "#62a0f5",
        ("agents_global", "agents_local"),
    ),
    GroupDef("skills", "Skills", "#ad93fb", ("skills",)),
    GroupDef(
        "system",
        "System & tools",
        "#35d0bc",
        ("baseline", "mcp", "cm_catalog", "notices"),
    ),
    GroupDef("chat", "Chat & reasoning", "#fb7b8f", ("chat", "reasoning")),
    GroupDef("compaction", "Compaction", "#94a3b8", ("compaction",)),
    GroupDef("other", "Other", "#9ca3af", ()),
)

GROUPS_BY_ID: dict[str, GroupDef] = {group.id: group for group in GROUPS}

_BUCKET_TO_GROUP: dict[str, str] = {
    bucket: group.id for group in GROUPS for bucket in group.buckets
}


def group_for_bucket(bucket_id: str | None) -> str:
    """Map an OpenCode bucket id to its display group (unknown -> other)."""
    if not isinstance(bucket_id, str):
        return "other"
    return _BUCKET_TO_GROUP.get(bucket_id, "other")
