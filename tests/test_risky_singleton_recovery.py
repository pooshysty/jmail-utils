from __future__ import annotations

from datetime import datetime, timezone
from typing import Sequence

import pytest

import jmail_utils.repair.cluster.recovery.engine as recovery_mod
from jmail_utils.corpus.sanitation import classify_document_sanitation
from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.repair.cluster.recovery.output import _materialize_cluster_documents
from jmail_utils.core.models import EmailDocument, EmailMessage


def _dt(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def _message(*, row_id: str, doc_id: str, sent_at: str, subject: str, sender: str, body: str, message_index: int) -> EmailMessage:
    return EmailMessage(row_id=row_id, doc_id=doc_id, message_index=message_index, sent_at=_dt(sent_at), subject=subject, sender=sender, body=body, metadata={})


def _document(doc_id: str, messages: list[EmailMessage]) -> EmailDocument:
    return EmailDocument(doc_id=doc_id, messages=tuple(messages), metadata={"email_drop_id": "original"})


class _FakeDocuments:
    def __init__(self, documents: Sequence[EmailDocument]) -> None:
        self._documents = {document.doc_id: document for document in documents}

    def fetch_documents(self, doc_ids: Sequence[str]) -> list[EmailDocument]:
        return [self._documents[doc_id] for doc_id in doc_ids if doc_id in self._documents]


def _strong_index_for_cluster(document: EmailDocument, cluster_id: str, config: MergeConfig) -> dict[str, dict[str, object]]:
    index = {"primary": {}, "supporting": {}}
    for message in document.messages:
        bundle = recovery_mod._message_key_bundle(message, config)
        for keys in bundle.primary_by_type.values():
            for key in keys:
                recovery_mod._index_add(index["primary"], key, cluster_id)
        for keys in bundle.supporting_by_type.values():
            for key in keys:
                recovery_mod._index_add(index["supporting"], key, cluster_id)
    return index


def test_build_strong_cluster_index_fails_on_missing_source_document() -> None:
    with pytest.raises(RuntimeError, match="missing fetched source document for recovery index: doc-missing"):
        recovery_mod.build_strong_cluster_index(
            _FakeDocuments(()),
            [recovery_mod.AssignmentRecord(doc_id="doc-missing", cluster_id="cluster_000001")],
            config=MergeConfig(),
            batch_size=1,
        )


def test_materialize_cluster_documents_fails_on_missing_source_document() -> None:
    with pytest.raises(RuntimeError, match="missing fetched source document for cluster materialization: doc-missing"):
        _materialize_cluster_documents(
            _FakeDocuments(()),
            [recovery_mod.AssignmentRecord(doc_id="doc-missing", cluster_id="cluster_000001")],
        )


def test_root_doc_mode_attaches_coherent_whole_document() -> None:
    config = MergeConfig()
    anchor_body = "Valdas!! You are confirmed to meet with Jeffrey at his Paris apartment this Saturday Jan 26 at 2pm!"
    existing = _document("existing-thread", [_message(row_id="existing-0", doc_id="existing-thread", sent_at="2019-01-25T15:00:00Z", subject="Meeting with Jeffrey", sender="assistant@example.com", body=anchor_body, message_index=0)])
    strong_index = _strong_index_for_cluster(existing, "cluster_000001", config)
    raw = _document("EFTA-root-doc-1", [
        _message(row_id="raw-0", doc_id="EFTA-root-doc-1", sent_at="2019-01-25T15:00:00Z", subject="Meeting with Jeffrey", sender="assistant@example.com", body=anchor_body, message_index=0),
        _message(row_id="raw-1", doc_id="EFTA-root-doc-1", sent_at="2019-01-25T16:00:00Z", subject="Re: Meeting with Jeffrey", sender="valdas@example.com", body="amazing! I will be there, thank you very much!", message_index=1),
        _message(row_id="raw-2", doc_id="EFTA-root-doc-1", sent_at="2019-01-25T16:05:00Z", subject="Re: Meeting with Jeffrey", sender="assistant@example.com", body="Great. See you Saturday.", message_index=2),
    ])
    plan = recovery_mod._plan_document_recovery(raw, strong_index, config, component_mode="root_doc", sanitation_decision=classify_document_sanitation(raw))
    assert plan.route == "whole_doc_attach"
    assert len(plan.components) == 1
    assert plan.components[0].component_doc_ids == ("EFTA-root-doc-1",)
    assert plan.summaries[0].status == "attach"
    assert plan.summaries[0].target_cluster_id == "cluster_000001"


def test_root_doc_mode_leaves_no_hit_doc_whole_instead_of_shredding() -> None:
    config = MergeConfig()
    strong_index = {"primary": {}, "supporting": {}}
    raw = _document("EFTA-root-doc-2", [
        _message(row_id="raw-0", doc_id="EFTA-root-doc-2", sent_at="2018-12-27T09:00:00Z", subject="9 east 71st street", sender="richard@example.com", body="Happy holidays. Are you still interested in the steam room project?", message_index=0),
        _message(row_id="raw-1", doc_id="EFTA-root-doc-2", sent_at="2019-01-15T09:05:00Z", subject="Re: 9 east 71st street", sender="vinny@example.com", body="No problem. Monday January 21st at 9am works for me.", message_index=1),
    ])
    plan = recovery_mod._plan_document_recovery(raw, strong_index, config, component_mode="root_doc", sanitation_decision=classify_document_sanitation(raw))
    assert plan.route == "whole_doc_leave_singleton"
    assert len(plan.components) == 1
    assert plan.summaries[0].status == "leave_singleton"


def test_root_doc_mode_falls_back_for_multi_year_bundle() -> None:
    config = MergeConfig()
    anchor_body = "Please issue below ticket for Elina before departure and confirm the passport details today."
    existing = _document("existing-travel-thread", [_message(row_id="existing-0", doc_id="existing-travel-thread", sent_at="2023-10-11T12:00:00Z", subject="Re: Flight for Elina", sender="natasha@example.com", body=anchor_body, message_index=0)])
    strong_index = _strong_index_for_cluster(existing, "cluster_000777", config)
    raw = _document("EFTA-root-doc-3", [
        _message(row_id="raw-0", doc_id="EFTA-root-doc-3", sent_at="2015-01-01T10:00:00Z", subject="Flight for Elina", sender="natasha@example.com", body="We still can void AA ticket, just let me know before departure.", message_index=0),
        _message(row_id="raw-1", doc_id="EFTA-root-doc-3", sent_at="2023-10-11T12:00:00Z", subject="Re: Flight for Elina", sender="natasha@example.com", body=anchor_body, message_index=1),
        _message(row_id="raw-2", doc_id="EFTA-root-doc-3", sent_at="2023-10-11T12:05:00Z", subject="Re: Flight for Elina", sender="lesley@example.com", body="correct...however now I am being told she may need to stay in washington", message_index=2),
    ])
    profile = recovery_mod.root_document_recovery_profile(raw, config=config, sanitation_decision=classify_document_sanitation(raw))
    assert profile.can_attach_whole_doc is False
    assert "multi_year_bundle" in profile.reasons
    plan = recovery_mod._plan_document_recovery(raw, strong_index, config, component_mode="root_doc", sanitation_decision=classify_document_sanitation(raw))
    assert plan.route.startswith("split_fallback")
    assert len(plan.components) > 1
    assert any(summary.status == "attach" for summary in plan.summaries)


def test_root_doc_mode_vetoes_larry_footer_whole_doc_attach() -> None:
    config = MergeConfig()
    anchor_body = "Sent from my iPhone\n\nPlease direct all scheduling inquiries to my office at: lhsoffice@lawrencesummers.com\n\nFollow me on twitter @lhsummers\n\nwww.larrysummers.com"
    existing = _document(
        "existing-larry-thread",
        [
            _message(
                row_id="existing-0",
                doc_id="existing-larry-thread",
                sent_at="2016-11-05T10:00:00Z",
                subject="How late u up?",
                sender="other@example.com",
                body=anchor_body,
                message_index=0,
            )
        ],
    )
    strong_index = _strong_index_for_cluster(existing, "cluster_000888", config)
    raw = _document(
        "EFTA-root-doc-4",
        [
            _message(
                row_id="raw-0",
                doc_id="EFTA-root-doc-4",
                sent_at="2016-11-03T10:00:00Z",
                subject="Strength and Persistence",
                sender="larry@example.com",
                body=anchor_body,
                message_index=0,
            ),
            _message(
                row_id="raw-1",
                doc_id="EFTA-root-doc-4",
                sent_at="2016-11-03T10:05:00Z",
                subject="Re: Strength and Persistence",
                sender="jeff@example.com",
                body="Glad to be a source of amusement.",
                message_index=1,
            ),
        ],
    )
    plan = recovery_mod._plan_document_recovery(
        raw,
        strong_index,
        config,
        component_mode="root_doc",
        sanitation_decision=classify_document_sanitation(raw),
    )
    assert plan.route == "whole_doc_leave_singleton_low_trust_anchor"
    assert any("low_trust_body_hash_anchor=larry_scheduling_footer" in note for note in plan.notes)
    assert plan.summaries[0].status == "leave_singleton"



def test_root_doc_mode_vetoes_contact_block_whole_doc_attach() -> None:
    config = MergeConfig()
    anchor_body = """Richard Kahn
HBRK Associates Inc.
575 Lexington Avenue 4th Floor
New York, NY 10022
tel █████████
fax █████████
cel █████████
"""
    existing = _document(
        "existing-kahn-thread",
        [
            _message(
                row_id="existing-0",
                doc_id="existing-kahn-thread",
                sent_at="2019-04-03T10:00:00Z",
                subject="Tax payment",
                sender="other@example.com",
                body=anchor_body,
                message_index=0,
            )
        ],
    )
    strong_index = _strong_index_for_cluster(existing, "cluster_000889", config)
    raw = _document(
        "EFTA-root-doc-5",
        [
            _message(
                row_id="raw-0",
                doc_id="EFTA-root-doc-5",
                sent_at="2019-04-01T10:00:00Z",
                subject="Telephone call",
                sender="richard@example.com",
                body=anchor_body,
                message_index=0,
            ),
            _message(
                row_id="raw-1",
                doc_id="EFTA-root-doc-5",
                sent_at="2019-04-01T10:05:00Z",
                subject="Re: Telephone call",
                sender="assistant@example.com",
                body="Can we speak tomorrow morning instead?",
                message_index=1,
            ),
        ],
    )
    plan = recovery_mod._plan_document_recovery(
        raw,
        strong_index,
        config,
        component_mode="root_doc",
        sanitation_decision=classify_document_sanitation(raw),
    )
    assert plan.route == "whole_doc_leave_singleton_low_trust_anchor"
    assert any("low_trust_body_hash_anchor=contact_block" in note for note in plan.notes)
    assert plan.summaries[0].status == "leave_singleton"



def test_root_doc_mode_vetoes_low_trust_split_component_attach() -> None:
    config = MergeConfig()
    anchor_body = """Richard Kahn
HBRK Associates Inc.
575 Lexington Avenue 4th Floor
New York, NY 10022
tel █████████
fax █████████
cel █████████
"""
    existing = _document(
        "existing-kahn-thread-2",
        [
            _message(
                row_id="existing-0",
                doc_id="existing-kahn-thread-2",
                sent_at="2019-04-03T10:00:00Z",
                subject="Tax payment",
                sender="other@example.com",
                body=anchor_body,
                message_index=0,
            )
        ],
    )
    strong_index = _strong_index_for_cluster(existing, "cluster_000890", config)
    raw = _document(
        "EFTA-root-doc-6",
        [
            _message(
                row_id="raw-0",
                doc_id="EFTA-root-doc-6",
                sent_at="2014-11-07T10:00:00Z",
                subject="Telephone call - November 7, 2014",
                sender="richard@example.com",
                body=anchor_body,
                message_index=0,
            ),
            _message(
                row_id="raw-1",
                doc_id="EFTA-root-doc-6",
                sent_at="2017-03-01T10:05:00Z",
                subject="Telephone call - November 7, 2014",
                sender="assistant@example.com",
                body="Can we speak tomorrow morning instead?",
                message_index=1,
            ),
        ],
    )
    plan = recovery_mod._plan_document_recovery(
        raw,
        strong_index,
        config,
        component_mode="root_doc",
        sanitation_decision=classify_document_sanitation(raw),
    )
    assert plan.route == "split_fallback_low_trust_anchor"
    assert any(note == "low_trust_component_vetoes=1" for note in plan.notes)
    assert all(summary.status != "attach" for summary in plan.summaries)



def test_root_doc_mode_keeps_valid_split_component_attach() -> None:
    config = MergeConfig()
    anchor_body = "Please issue below ticket for Elina before departure and confirm the passport details today."
    existing = _document(
        "existing-travel-thread-2",
        [
            _message(
                row_id="existing-0",
                doc_id="existing-travel-thread-2",
                sent_at="2023-10-11T12:00:00Z",
                subject="Re: Flight for Elina",
                sender="natasha@example.com",
                body=anchor_body,
                message_index=0,
            )
        ],
    )
    strong_index = _strong_index_for_cluster(existing, "cluster_000891", config)
    raw = _document(
        "EFTA-root-doc-7",
        [
            _message(
                row_id="raw-0",
                doc_id="EFTA-root-doc-7",
                sent_at="2015-01-01T10:00:00Z",
                subject="Flight for Elina",
                sender="natasha@example.com",
                body="We still can void AA ticket, just let me know before departure.",
                message_index=0,
            ),
            _message(
                row_id="raw-1",
                doc_id="EFTA-root-doc-7",
                sent_at="2023-10-11T12:00:00Z",
                subject="Re: Flight for Elina",
                sender="natasha@example.com",
                body=anchor_body,
                message_index=1,
            ),
        ],
    )
    plan = recovery_mod._plan_document_recovery(
        raw,
        strong_index,
        config,
        component_mode="root_doc",
        sanitation_decision=classify_document_sanitation(raw),
    )
    assert plan.route.startswith("split_fallback")
    assert not any(note.startswith("low_trust_component_vetoes=") for note in plan.notes)
    assert any(summary.status == "attach" for summary in plan.summaries)



def test_low_trust_split_component_reason_catches_multi_message_contact_block_component() -> None:
    config = MergeConfig()
    body_a = """Richard Kahn
HBRK Associates Inc.
575 Lexington Avenue 4th Floor
New York, NY 10022
tel 2129711306
fax 2123200381
cel 9171234567
"""
    body_b = """Noam will not be on call today
Richard Kahn
HBRK Associates Inc.
575 Lexington Avenue 4th Floor
New York, NY 10022
tel 2129711306
fax 2123200381
cel 9171234567
"""
    existing = _document(
        "existing-kahn-thread-3",
        [
            _message(
                row_id="existing-0",
                doc_id="existing-kahn-thread-3",
                sent_at="2019-04-03T10:00:00Z",
                subject="Tax payment",
                sender="other@example.com",
                body=body_a,
                message_index=0,
            )
        ],
    )
    strong_index = _strong_index_for_cluster(existing, "cluster_000892", config)
    component_doc = _document(
        "EFTA-root-doc-8::component:000",
        [
            _message(
                row_id="raw-0",
                doc_id="EFTA-root-doc-8::component:000",
                sent_at="2019-04-01T10:00:00Z",
                subject="Telephone call",
                sender="richard@example.com",
                body=body_a,
                message_index=0,
            ),
            _message(
                row_id="raw-1",
                doc_id="EFTA-root-doc-8::component:000",
                sent_at="2019-04-01T10:05:00Z",
                subject="Re: Telephone call",
                sender="richard@example.com",
                body=body_b,
                message_index=1,
            ),
        ],
    )
    component = recovery_mod.RecoveredComponent(
        source_doc_id="EFTA-root-doc-8",
        component_index=0,
        component_doc_ids=("EFTA-root-doc-8::recovered:000", "EFTA-root-doc-8::recovered:001"),
        document=component_doc,
        message_count=2,
    )
    summary = recovery_mod._ProbeSummary(
        status="attach",
        target_cluster_id="cluster_000892",
        primary_hit_count=1,
        hit_key_types=("body_hash",),
    )
    reason = recovery_mod._low_trust_split_component_body_hash_anchor_reason(component, strong_index, config, summary)
    assert reason == "contact_block"
