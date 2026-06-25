from __future__ import annotations

from datetime import datetime, timezone

import pytest

from jmail_utils.core.models import EmailDocument, EmailMessage
from jmail_utils.repair.cluster.heuristics.clustering import (
    cluster_from_prepared_and_evidence,
    generate_document_evidence_from_prepared,
)
from jmail_utils.repair.cluster.heuristics.models import DocumentComparison, MergeConfig
from jmail_utils.repair.cluster.heuristics.policies import (
    GLOBAL_DEDUPE_POLICY,
    GLOBAL_DEDUPE_WITH_ATTACH_POLICY,
    SCOPED_THREAD_POLICY,
)
from jmail_utils.repair.cluster.heuristics.prepare import prepare_document
from jmail_utils.repair.cluster.membership import (
    NullEvidenceSink,
    build_cluster_membership,
)


class _CaptureSink:
    def __init__(self) -> None:
        self.comparisons: list[DocumentComparison] = []

    @property
    def rows_written(self) -> int:
        return len(self.comparisons)

    def observe(self, comparison: DocumentComparison) -> None:
        self.comparisons.append(comparison)


def _message(
    doc_id: str,
    body: str,
    *,
    row_id: str | None = None,
    sent_at: str = "2014-01-02T12:00:00+00:00",
    subject: str | None = "Meeting logistics",
    sender: str | None = "alice@example.com",
    to_recipients: str = "bob@example.com",
    message_index: int = 0,
) -> EmailMessage:
    return EmailMessage(
        row_id=row_id or f"row-{doc_id}-{message_index}",
        doc_id=doc_id,
        message_index=message_index,
        sent_at=datetime.fromisoformat(sent_at).astimezone(timezone.utc),
        subject=subject,
        sender=sender,
        body=body,
        metadata={"to_recipients": to_recipients} if to_recipients else {},
    )


def _document(
    doc_id: str,
    body: str,
    *,
    sent_at: str = "2014-01-02T12:00:00+00:00",
    subject: str | None = "Meeting logistics",
    sender: str | None = "alice@example.com",
    to_recipients: str = "bob@example.com",
) -> EmailDocument:
    return EmailDocument(
        doc_id=doc_id,
        messages=(
            _message(
                doc_id,
                body,
                sent_at=sent_at,
                subject=subject,
                sender=sender,
                to_recipients=to_recipients,
            ),
        ),
    )


def _prepared(documents: list[EmailDocument], config: MergeConfig) -> tuple:
    return tuple(prepare_document(document, config) for document in documents)


def _membership_groups(result) -> set[frozenset[str]]:
    return {frozenset(cluster.doc_ids) for cluster in result.clusters}


def _old_groups(prepared, config: MergeConfig, policy) -> set[frozenset[str]]:
    evidence = generate_document_evidence_from_prepared(prepared, config)
    clusters = cluster_from_prepared_and_evidence(prepared, evidence, config, policy)
    return {frozenset(cluster.doc_ids) for cluster in clusters}


def test_build_cluster_membership_links_duplicate_documents_like_evidence_path() -> None:
    config = MergeConfig()
    documents = [
        _document("doc-1", "Please confirm the meeting location tomorrow at the office with the team."),
        _document("doc-2", "Please confirm the meeting location tomorrow at the office with the team."),
    ]
    prepared = _prepared(documents, config)
    sink = _CaptureSink()

    result = build_cluster_membership(prepared, config, SCOPED_THREAD_POLICY, evidence_sink=sink)

    assert _membership_groups(result) == _old_groups(prepared, config, SCOPED_THREAD_POLICY)
    assert result.clusters == (result.clusters[0],)
    assert result.clusters[0].doc_ids == ("doc-1", "doc-2")
    assert result.candidate_pair_count == 1
    assert result.related_comparison_count == 1
    assert sink.rows_written == 1
    assert sink.comparisons[0].is_related is True


def test_build_cluster_membership_keeps_unrelated_singletons() -> None:
    config = MergeConfig()
    documents = [
        _document("doc-a", "Project Alpha kickoff and budget planning notes.", subject="Project Alpha"),
        _document(
            "doc-b",
            "Dinner reservation confirmation for eight people downtown.",
            subject="Dinner",
            sender="carol@example.com",
            to_recipients="dan@example.com",
        ),
    ]
    prepared = _prepared(documents, config)
    sink = _CaptureSink()

    result = build_cluster_membership(prepared, config, SCOPED_THREAD_POLICY, evidence_sink=sink)

    assert _membership_groups(result) == _old_groups(prepared, config, SCOPED_THREAD_POLICY)
    assert tuple(cluster.doc_ids for cluster in result.clusters) == (("doc-a",), ("doc-b",))
    assert result.candidate_pair_count == 1
    assert result.related_comparison_count == 0
    assert sink.rows_written == 0


def test_build_cluster_membership_attaches_low_information_singletons() -> None:
    config = MergeConfig()
    prompt = EmailDocument(
        doc_id="prompt",
        messages=(
            _message(
                "prompt",
                "What is Darren's call back number?",
                row_id="prompt-1",
                sent_at="2015-09-10T23:19:00+00:00",
                subject="RE: NES WT to Tes",
                sender="Jj Litchford",
                to_recipients="Amanda Kirby",
            ),
        ),
    )
    later_slice = EmailDocument(
        doc_id="later-slice",
        messages=(
            _message(
                "later-slice",
                "But wires under $50,000 don't need a callback. Just a signature verification",
                row_id="later-1",
                sent_at="2015-09-11T00:20:00+00:00",
                subject="RE: NES WT to Tes",
                sender="Amanda Kirby",
                to_recipients="Jj Litchford",
                message_index=0,
            ),
            _message(
                "later-slice",
                "Man I am not good at this.",
                row_id="later-2",
                sent_at="2015-09-11T00:22:19+00:00",
                subject="RE: NES WT to Tes",
                sender="Jj Litchford",
                to_recipients="Amanda Kirby",
                message_index=1,
            ),
        ),
    )
    prepared = _prepared([prompt, later_slice], config)

    strict = build_cluster_membership(prepared, config, GLOBAL_DEDUPE_POLICY)
    attached = build_cluster_membership(prepared, config, GLOBAL_DEDUPE_WITH_ATTACH_POLICY)

    assert _membership_groups(strict) == _old_groups(prepared, config, GLOBAL_DEDUPE_POLICY)
    assert _membership_groups(attached) == _old_groups(prepared, config, GLOBAL_DEDUPE_WITH_ATTACH_POLICY)
    assert _membership_groups(strict) == {frozenset({"prompt"}), frozenset({"later-slice"})}
    assert _membership_groups(attached) == {frozenset({"prompt", "later-slice"})}


def test_build_cluster_membership_handles_bucketed_candidate_generation() -> None:
    config = MergeConfig()
    original = _document(
        "original",
        "Abigail told me the result...all I can say is I feel sorry. You violated your own number 1 rule.",
        sent_at="2008-06-26T21:45:03+00:00",
        subject="(no subject)",
        sender="Wexner, Les <LesW@Limitedbrands.com>",
        to_recipients="jeeproject@yahoo.com",
    )
    reply = _document(
        "reply",
        (
            "no excuse\n\n"
            "From: Wexner, Les <LesW@Limitedbrands.com>\n"
            "To: jeeproject@yahoo.com\n"
            "Abigail told me the result...all I can say is I feel sorry. "
            "You violated your own number 1 rule."
        ),
        sent_at="2008-06-27T00:14:06+00:00",
        subject="Re:",
        sender="J. Epstein <jeeproject@yahoo.com>",
        to_recipients="lesw@limitedbrands.com",
    )
    fillers = [
        _document(
            f"filler-{index:02d}",
            f"placeholder body {index}",
            sent_at=f"2008-07-{(index % 28) + 1:02d}T12:00:00+00:00",
            subject=f"filler subject {index}",
            sender=f"person-{index}@example.com",
            to_recipients="",
        )
        for index in range(config.exhaustive_pair_limit + 1)
    ]
    prepared = _prepared([original, reply, *fillers], config)

    result = build_cluster_membership(prepared, config, SCOPED_THREAD_POLICY)

    assert result.candidate_pair_count < (len(prepared) * (len(prepared) - 1)) // 2
    assert _membership_groups(result) == _old_groups(prepared, config, SCOPED_THREAD_POLICY)
    assert frozenset({"original", "reply"}) in _membership_groups(result)


def test_build_cluster_membership_returns_stable_ordering() -> None:
    config = MergeConfig()
    documents = [
        _document("pair-late", "Shared body text for the first pair.", sent_at="2014-01-01T12:02:00+00:00"),
        _document("pair-early", "Shared body text for the first pair.", sent_at="2014-01-01T12:00:00+00:00"),
        _document(
            "single-b",
            "Quarterly tax filing reminder and accountant checklist.",
            subject="Tax filing",
            sender="tax@example.com",
            to_recipients="filing@example.com",
        ),
        _document(
            "single-a",
            "Concert ticket pickup window and seat assignment details.",
            subject="Concert tickets",
            sender="box-office@example.com",
            to_recipients="guest@example.com",
        ),
    ]
    prepared = _prepared(documents, config)

    result = build_cluster_membership(prepared, config, SCOPED_THREAD_POLICY)

    assert tuple(cluster.doc_ids for cluster in result.clusters) == (
        ("pair-early", "pair-late"),
        ("single-a",),
        ("single-b",),
    )


def test_build_cluster_membership_rejects_duplicate_doc_ids() -> None:
    config = MergeConfig()
    prepared = _prepared(
        [
            _document("duplicate", "First body"),
            _document("duplicate", "Second body"),
        ],
        config,
    )

    with pytest.raises(ValueError, match="duplicate prepared document ids"):
        build_cluster_membership(prepared, config, SCOPED_THREAD_POLICY)


def test_null_evidence_sink_never_counts_rows() -> None:
    sink = NullEvidenceSink()
    assert sink.rows_written == 0
