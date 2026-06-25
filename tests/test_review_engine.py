from __future__ import annotations

import json
from pathlib import Path
import sys

from jmail_utils.cli.parser import build_parser
from jmail_utils.core.models import EmailDocument, EmailMessage
from jmail_utils.repair.cluster.audit import ClusterMemberRecord, ClusterQueueEntry
from jmail_utils.review.data.overrides import SCHEMA_VERSION
from jmail_utils.review.engine.entity_server import entity_review_state
from jmail_utils.review.engine.queue import (
    append_review_decision,
    latest_review_decisions_by_case,
    load_review_cases,
    review_case_from_cluster_entry,
    review_case_from_split_queue_row,
    review_decision_record,
    write_review_cases,
)
from jmail_utils.review.engine.server import (
    ReviewQueueIndex,
    _extract_audio_upload,
    _openai_multipart_body,
    transcribe_note_audio,
)


def _document(
    doc_id: str = "EFTA01268347",
    *,
    source_key: str = "doj_epstein_files_transparency_act",
    body: str = "Top message\n\nOn Jan 15, 2019, at 4:54 PM, wrote:\nNested body",
) -> EmailDocument:
    return EmailDocument(
        doc_id=doc_id,
        messages=(
            EmailMessage(
                row_id=f"row-{doc_id}",
                doc_id=doc_id,
                message_index=0,
                sent_at=None,
                subject="Source subject",
                sender="Source <source@example.com>",
                body=body,
                metadata={"to_recipients": "[]", "cc_recipients": "[]", "bcc_recipients": "[]"},
            ),
        ),
        metadata={"document_source_key": source_key, "row_source_keys": (source_key,)},
    )


def _split_row(**overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "review_id": "split-review-00001",
        "hypothesis_label": "candidate_missing_split",
        "review_bucket": "missing_split_hypothesis",
        "doc_id": "EFTA01268347",
        "jmail_url": "https://jmail.world/thread/EFTA01268347?view=inbox",
        "source_key": "doj_epstein_files_transparency_act",
        "source_family": "official_release",
        "source_label": "DOJ / Epstein Files Transparency Act release",
        "row_id": "row-EFTA01268347",
        "message_index": "0",
        "candidate_index": "0",
        "line_start": "2",
        "line_end": "4",
        "severity": "high",
        "evidence_score": "6.5",
        "marker_type": "compact_header_block",
        "reason_codes": "compact_header_block | likely_missing_split",
        "possible_missing_split": "True",
        "likely_already_split": "False",
        "possible_missing_cluster_split": "False",
        "likely_split_elsewhere_in_cluster": "False",
        "parsed_from": "Redacted sender",
        "parsed_date": "2019-01-15T16:54:00",
        "parsed_subject": "Nested subject",
        "source_sender": "Source <source@example.com>",
        "source_subject": "Source subject",
        "snippet_before": "Top message",
        "snippet_after": "Nested body",
        "cluster_match_doc_ids": "EFTA00000001",
        "cluster_match_jmail_urls": "https://jmail.world/thread/EFTA00000001?view=inbox",
        "body_fingerprint": "abc123",
    }
    row.update(overrides)
    return row


def test_split_review_case_includes_source_refs_current_split_and_proposal() -> None:
    case = review_case_from_split_queue_row(
        _split_row(),
        _document(),
        source_pdf_lookup={
            "efta01268347": {
                "source_pdf_url": "https://filestein.com/pdf/3405",
                "requires_mirror_lookup": False,
            }
        },
    )

    assert case["record_type"] == "document_review_case"
    assert case["task_type"] == "split_boundary"
    assert case["case_id"] == "split_boundary:EFTA01268347:row-EFTA01268347:0:0"
    assert case["current_split"]["message_count"] == 1
    assert {"type": "jmail_url", "label": "EFTA01268347", "value": "https://jmail.world/thread/EFTA01268347?view=inbox"} in case[
        "current_split"
    ]["source_refs"]
    assert {"type": "source_pdf_url", "label": "source PDF for EFTA01268347", "value": "https://filestein.com/pdf/3405"} in case[
        "current_split"
    ]["source_refs"]
    assert case["proposed_splits"][0]["line_start"] == 2
    assert case["proposed_splits"][0]["parsed_from"] == "Redacted sender"
    assert {"type": "source_pdf_url", "label": "source PDF for EFTA01268347", "value": "https://filestein.com/pdf/3405"} in case[
        "source_refs"
    ]
    assert [option["value"] for option in case["decision_options"]] == [
        "current_document_split_correct",
        "proposed_split_correct",
        "needs_different_split",
        "uncertain",
    ]
    assert [option["label"] for option in case["decision_options"]] == [
        "No change -- current split is correct",
        "Wrong split -- proposed split fixes it",
        "Wrong split -- but proposed split is wrong too",
        "Uncertain / needs investigation",
    ]
    assert all(option["description"] for option in case["decision_options"])
    assert case["input_hash"]


def test_review_decision_append_and_latest_loader(tmp_path: Path) -> None:
    case = review_case_from_split_queue_row(_split_row(), _document())
    queue_path = write_review_cases(tmp_path / "queue.jsonl", [case])
    loaded = load_review_cases(queue_path)
    decision = review_decision_record(
        loaded[0],
        decision="proposed_split_correct",
        selected_proposal_id="split-candidate-0",
        reviewer="reviewer-a",
        note="raw PDF confirms boundary",
        reviewed_at="2026-06-11T12:00:00Z",
    )
    decisions_path = append_review_decision(tmp_path / "decisions.jsonl", decision)

    latest = latest_review_decisions_by_case(decisions_path)

    assert latest[case["case_id"]]["decision"] == "proposed_split_correct"
    assert latest[case["case_id"]]["documents_have_identical_emails"] is False
    assert latest[case["case_id"]]["case_snapshot"]["input_hash"] == case["input_hash"]

    reocr_decision = review_decision_record(
        loaded[0],
        decision="needs_different_split",
        recommend_reocr=True,
        reviewed_at="2026-06-11T12:05:00Z",
    )
    assert reocr_decision["recommend_reocr"] is True
    assert reocr_decision["decision"] == "needs_different_split"


def test_review_queue_index_filters_open_and_completed_cases(tmp_path: Path) -> None:
    case_a = review_case_from_split_queue_row(_split_row(), _document())
    case_b = review_case_from_split_queue_row(
        _split_row(
            review_id="split-review-00002",
            doc_id="EFTA01268348",
            row_id="row-EFTA01268348",
        ),
        _document("EFTA01268348"),
    )
    queue_path = write_review_cases(tmp_path / "queue.jsonl", [case_a, case_b])

    queue_index = ReviewQueueIndex(queue_path)
    reviewed_case_ids = {case_a["case_id"]}

    open_page = queue_index.page(reviewed_case_ids=reviewed_case_ids, completion_filter="open")
    completed_page = queue_index.page(reviewed_case_ids=reviewed_case_ids, completion_filter="completed")

    assert open_page["total"] == 1
    assert open_page["cases"][0]["case_id"] == case_b["case_id"]
    assert completed_page["total"] == 1
    assert completed_page["cases"][0]["case_id"] == case_a["case_id"]


def test_cluster_review_case_uses_sample_documents() -> None:
    entry = ClusterQueueEntry(
        cluster_id="cluster-a",
        cluster_size=2,
        source_doc_count=2,
        example_doc_id="doc-a",
        top_subjects="Subject A",
        top_senders="sender-a@example.com",
    )
    members = (
        ClusterMemberRecord(
            doc_id="doc-a",
            source_doc_id="",
            is_sanitized_fragment=False,
            fragment_ordinal=None,
            document=_document("doc-a", source_key="jeeproject_yahoo_leak", body="First body"),
            preview_subject="Subject A",
            preview_sender="sender-a@example.com",
            preview_text="First body",
        ),
        ClusterMemberRecord(
            doc_id="doc-b",
            source_doc_id="",
            is_sanitized_fragment=False,
            fragment_ordinal=None,
            document=_document("doc-b", source_key="jeeproject_yahoo_leak", body="Second body"),
            preview_subject="Subject A",
            preview_sender="sender-a@example.com",
            preview_text="Second body",
        ),
    )

    case = review_case_from_cluster_entry(entry, members, cluster_output_dir="maps", members_per_case=2)

    assert case["task_type"] == "duplicate_cluster"
    assert case["review_bucket"] == "ordinary_cluster"
    assert case["doc_ids"] == ["doc-a", "doc-b"]
    assert len(case["candidate_documents"]) == 2
    assert case["candidate_documents"][0]["source_refs"]
    assert case["decision_options"][0]["value"] == "cluster_correct"
    assert [option["label"] for option in case["decision_options"]] == [
        "Cluster is correct",
        "Cluster is incorrect",
        "Uncertain / needs investigation",
    ]
    incorrect = review_decision_record(
        case,
        decision="cluster_incorrect",
        reviewed_at="2026-06-11T12:10:00Z",
    )
    assert incorrect["decision"] == "cluster_incorrect"
    pure_duplicate = review_decision_record(
        case,
        decision="cluster_correct",
        documents_have_identical_emails=True,
        reviewed_at="2026-06-11T12:15:00Z",
    )
    assert pure_duplicate["documents_have_identical_emails"] is True


def test_review_parser_smoke() -> None:
    build_args = build_parser().parse_args(
        [
            "review",
            "build-queue",
            "--file",
            "emails.parquet",
            "--out",
            "review/queues/review_queue.jsonl",
        ]
    )
    serve_args = build_parser().parse_args(
        [
            "review",
            "serve",
            "documents",
            "--queue",
            "review/queues/review_queue.jsonl",
            "--port",
            "8766",
        ]
    )
    serve_entities_args = build_parser().parse_args(
        [
            "review",
            "serve",
            "entities",
            "--maps-dir",
            "maps",
            "--overrides-dir",
            "review/overrides",
        ]
    )
    decide_args = build_parser().parse_args(
        [
            "review",
            "decide",
            "--queue",
            "review/queues/review_queue.jsonl",
            "--case-id",
            "case-a",
            "--decision",
            "uncertain",
            "--documents-are-identical-email-sets",
            "--recommend-reocr",
        ]
    )

    assert build_args.command == "review"
    assert build_args.review_command == "build-queue"
    assert build_args.limit is None
    assert build_args.split_limit is None
    assert build_args.split_per_bucket is None
    assert build_args.cluster_limit is None
    assert build_args.split_scan_limit_per_source == 500
    assert serve_args.review_serve_command == "documents"
    assert serve_args.port == 8766
    assert serve_entities_args.review_serve_command == "entities"
    assert decide_args.decision == "uncertain"
    assert decide_args.documents_are_identical_email_sets is True
    assert decide_args.recommend_reocr is True


def test_entity_review_state_summarizes_generated_queues_and_overrides(tmp_path: Path) -> None:
    maps_dir = tmp_path / "maps"
    overrides_dir = tmp_path / "review" / "overrides"
    maps_dir.mkdir()
    overrides_dir.mkdir(parents=True)
    (maps_dir / "entity_group_anchor_queue.jsonl").write_text(
        json.dumps({"group_id": "g-1", "canonical_name": "Jane Doe", "recommended_action": "review"})
        + "\n",
        encoding="utf-8",
    )
    (maps_dir / "entity_group_review_queue.jsonl").write_text(
        json.dumps({"group_id": "g-2", "raw_contact": "J. Doe <jane@example.com>"}) + "\n",
        encoding="utf-8",
    )
    (overrides_dir / "entity_names.jsonl").write_text(
        json.dumps(
            {
                "schema_version": SCHEMA_VERSION,
                "record_type": "entity_name_decision",
                "group_id": "g-1",
                "canonical_name": "Jane Doe",
                "canonical_email": "jane@example.com",
                "raw_contact": "Jane Doe <jane@example.com>",
                "decision_type": "anchor",
                "decision": "accept",
                "note": "",
                "created_at": "2026-06-13T00:00:00Z",
                "legacy": {},
            }
        )
        + "\n",
        encoding="utf-8",
    )

    state = entity_review_state(maps_dir=maps_dir, overrides_dir=overrides_dir)

    assert state["queues"]["anchor"]["total"] == 1
    assert state["queues"]["variant"]["total"] == 1
    assert state["overrides"]["entity_names"]["total"] == 1
    assert state["overrides"]["entity_names"]["record_types"] == {"entity_name_decision": 1}
    assert state["overrides"]["entity_group_links"]["total"] == 0


def test_extract_audio_upload_keeps_audio_bytes() -> None:
    body = (
        b"--boundary-1\r\n"
        b'Content-Disposition: form-data; name="audio"; filename="note.webm"\r\n'
        b"Content-Type: audio/webm\r\n"
        b"\r\n"
        b"abc\r\n--boundary-1--\r\n"
    )

    audio, filename, content_type = _extract_audio_upload(body, "multipart/form-data; boundary=boundary-1")

    assert audio == b"abc"
    assert filename == "note.webm"
    assert content_type == "audio/webm"


def test_openai_transcription_body_includes_prompt_and_language() -> None:
    body, content_type = _openai_multipart_body(
        audio=b"RIFFfake",
        filename="note.wav",
        content_type="audio/wav",
        model="gpt-4o-transcribe",
        prompt="review note dictation",
        language="en",
    )

    assert content_type.startswith("multipart/form-data; boundary=")
    assert b'name="model"\r\n\r\ngpt-4o-transcribe' in body
    assert b'name="prompt"\r\n\r\nreview note dictation' in body
    assert b'name="language"\r\n\r\nen' in body
    assert b'name="file"; filename="note.wav"' in body


def test_transcribe_note_audio_uses_configured_local_command(tmp_path: Path, monkeypatch) -> None:
    script = tmp_path / "fake_stt.py"
    script.write_text("import sys\nprint('review note transcript')\n", encoding="utf-8")
    monkeypatch.setenv("JMAIL_STT_COMMAND", f"{sys.executable} {script}")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    assert transcribe_note_audio(b"audio-bytes", filename="note.webm") == "review note transcript"
