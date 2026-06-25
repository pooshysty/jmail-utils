from __future__ import annotations

import importlib.util


def _find_spec(name: str):
    try:
        return importlib.util.find_spec(name)
    except ModuleNotFoundError:
        return None


def test_legacy_compatibility_modules_stay_deleted() -> None:
    assert _find_spec("jmail_utils.alias") is None
    assert _find_spec("jmail_utils.audit") is None
    assert _find_spec("jmail_utils.build") is None
    assert _find_spec("jmail_utils.cluster") is None
    assert _find_spec("jmail_utils.config") is None
    assert _find_spec("jmail_utils.config.defaults") is None
    assert _find_spec("jmail_utils.artifact_csv") is None
    assert _find_spec("jmail_utils.artifacts") is None
    assert _find_spec("jmail_utils.core.csv") is None
    assert _find_spec("jmail_utils.core.disjoint_set") is None
    assert _find_spec("jmail_utils.core.deps") is None
    assert _find_spec("jmail_utils.core.fuzz") is None
    assert _find_spec("jmail_utils.corpus.access") is None
    assert _find_spec("jmail_utils.corpus.access_base") is None
    assert _find_spec("jmail_utils.corpus.access_documents") is None
    assert _find_spec("jmail_utils.corpus.access_shared") is None
    assert _find_spec("jmail_utils.corpus.duckdb_store") is None
    assert _find_spec("jmail_utils.corpus.store") is None
    assert _find_spec("jmail_utils.render") is None
    assert _find_spec("jmail_utils.models") is None
    assert _find_spec("jmail_utils.models.email") is None
    assert _find_spec("jmail_utils.models.cluster") is None
    assert _find_spec("jmail_utils.models.search") is None
    assert _find_spec("jmail_utils.search.contacts_matching") is None
    assert _find_spec("jmail_utils.search.contacts_models") is None
    assert _find_spec("jmail_utils.search.contacts_scopes") is None
    assert _find_spec("jmail_utils.search.contacts_shared") is None
    assert _find_spec("jmail_utils.search.contacts_source") is None
    assert _find_spec("jmail_utils.search.corpus_access") is None
    assert _find_spec("jmail_utils.search.linked_clusters") is None
    assert _find_spec("jmail_utils.repair.entities.entity_groups") is None
    assert _find_spec("jmail_utils.repair.entities.entity_resolution") is None
    assert _find_spec("jmail_utils.repair.entities.review") is None
    assert _find_spec("jmail_utils.repair.cluster.heuristics.engine_shared") is None
    assert _find_spec("jmail_utils.repair.cluster.heuristics.evidence") is None
    assert _find_spec("jmail_utils.repair.cluster.recovery.engine_shared") is None
    assert _find_spec("jmail_utils.repair.cluster.importers") is None
    assert _find_spec("jmail_utils.repair.audit.nested_messages") is None
    assert _find_spec("jmail_utils.repair.audit.nested_messages_api") is None
    assert _find_spec("jmail_utils.repair.audit.nested_messages_detectors") is None
    assert _find_spec("jmail_utils.repair.audit.nested_messages_examples") is None
    assert _find_spec("jmail_utils.repair.audit.nested_messages_linked") is None
    assert _find_spec("jmail_utils.repair.audit.nested_messages_matching") is None
    assert _find_spec("jmail_utils.repair.audit.nested_messages_models") is None
    assert _find_spec("jmail_utils.repair.audit.nested_messages_shared") is None
    assert _find_spec("jmail_utils.repair.audit.nested_messages_text") is None
