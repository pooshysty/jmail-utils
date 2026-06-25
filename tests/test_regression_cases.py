from __future__ import annotations

import json
from pathlib import Path

import pytest

from jmail_utils.repair.cluster.heuristics.engine import cluster_documents
from jmail_utils.core.models import EmailDocument, EmailMessage
from jmail_utils.normalize.datetime import parse_datetime


FIXTURE_DIR = Path(__file__).parent / "fixtures" / "regressions"



def _load_regression_fixture(path: Path) -> tuple[dict[str, object], list[EmailDocument]]:
    payload = json.loads(path.read_text())
    documents: list[EmailDocument] = []
    for document in payload["documents"]:
        documents.append(
            EmailDocument(
                doc_id=document["doc_id"],
                metadata=document.get("metadata", {}),
                messages=tuple(
                    EmailMessage(
                        row_id=message["row_id"],
                        doc_id=document["doc_id"],
                        message_index=message["message_index"],
                        sent_at=parse_datetime(message["sent_at"]),
                        subject=message["subject"],
                        sender=message["sender"],
                        body=message["body"],
                        metadata=message.get("metadata", {}),
                    )
                    for message in document["messages"]
                ),
            )
        )
    return payload, documents


@pytest.mark.parametrize("fixture_path", sorted(FIXTURE_DIR.glob("*.json")), ids=lambda path: path.stem)
def test_active_regression_cases_cluster_together(fixture_path: Path) -> None:
    payload, documents = _load_regression_fixture(fixture_path)
    clusters = cluster_documents(documents)
    cluster_map = {doc_id: set(cluster.doc_ids) for cluster in clusters for doc_id in cluster.doc_ids}
    active_cases = payload["active_cases"]
    assert active_cases, f"fixture unexpectedly has no active cases: {fixture_path.name}"
    for case in active_cases:
        expected_doc_ids = set(case["present_doc_ids"])
        distractor_doc_ids = set(case["distractor_doc_ids"])
        actual_cluster = cluster_map[case["present_doc_ids"][0]]
        assert expected_doc_ids.issubset(actual_cluster), (
            fixture_path.name,
            case["case_index"],
            case["label"],
            sorted(expected_doc_ids),
            sorted(actual_cluster),
        )
        assert not (actual_cluster & distractor_doc_ids), (
            fixture_path.name,
            case["case_index"],
            case["label"],
            sorted(distractor_doc_ids),
            sorted(actual_cluster),
        )
