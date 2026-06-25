"""Public façade for resolved participant entity table construction."""

from __future__ import annotations

from jmail_utils.repair.entities.resolution.build import build_resolved_entity_tables, export_resolved_entity_tables
from jmail_utils.repair.entities.resolution.index import build_group_summary_index, resolve_group_id
from jmail_utils.repair.entities.resolution.models import NameReviewState, SafeAliasBuildReport
from jmail_utils.repair.entities.resolution.overrides import (
    load_group_anchor_overrides,
    load_group_link_overrides,
    load_name_review_state,
    require_overrides_dir,
)
from jmail_utils.repair.entities.resolution.safe_aliases import (
    alias_maps_from_entity_mapping_rows,
    load_alias_maps_from_entity_mapping_table,
    load_safe_alias_maps_from_entity_mapping_table,
    safe_alias_maps_from_entity_mapping_rows,
)
__all__ = [
    "NameReviewState",
    "SafeAliasBuildReport",
    "alias_maps_from_entity_mapping_rows",
    "build_group_summary_index",
    "build_resolved_entity_tables",
    "export_resolved_entity_tables",
    "load_alias_maps_from_entity_mapping_table",
    "load_group_anchor_overrides",
    "load_group_link_overrides",
    "load_name_review_state",
    "load_safe_alias_maps_from_entity_mapping_table",
    "require_overrides_dir",
    "resolve_group_id",
    "safe_alias_maps_from_entity_mapping_rows",
]
