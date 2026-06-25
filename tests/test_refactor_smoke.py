from __future__ import annotations

from datetime import datetime

import pytest

from jmail_utils.cli.parser import build_parser
from jmail_utils.core.artifacts import DEFAULT_PARQUET, pipe_join, pipe_split
from jmail_utils.corpus.connection import CorpusConnection
from jmail_utils.repair.cluster.heuristics.engine import compare_messages
from jmail_utils.repair.cluster.heuristics.identifiers import extract_strong_identifiers
from jmail_utils.repair.cluster.heuristics.models import MergeConfig
from jmail_utils.repair.cluster.heuristics.prepare import prepare_document
from jmail_utils.core.models import EmailDocument, EmailMessage
from jmail_utils.normalize.contacts import normalize_name_key
from jmail_utils.normalize.datetime import parse_datetime
from jmail_utils.normalize.subject import normalize_subject


def test_normalize_direct_module_smoke() -> None:
    assert parse_datetime("2020-01-02T03:04:05").year == 2020
    assert normalize_subject("Re: FW: Hello, World!") == "hello world"
    assert normalize_name_key("Doe, John <john@example.com>") == "john doe"


def test_core_csv_helpers_smoke() -> None:
    assert pipe_join(["a", "", "b"]) == "a | b"
    assert pipe_split("a | b") == ("a", "b")


def test_cluster_heuristics_direct_module_smoke() -> None:
    message = EmailMessage(
        row_id="row-1",
        doc_id="doc-1",
        message_index=0,
        sent_at=datetime(2020, 1, 1, 12, 0),
        subject="Order # ABC12345",
        sender="Sender <sender@example.com>",
        body="Tracking number: ZZ999999",
    )
    document = EmailDocument(doc_id="doc-1", messages=(message,), metadata={})

    assert extract_strong_identifiers(message.subject, message.body) == frozenset(
        {"order:abc12345", "tracking:zz999999"}
    )
    prepared = prepare_document(document, MergeConfig())
    assert prepared.document.doc_id == "doc-1"
    assert "order:abc12345" in prepared.strong_identifiers
    comparison = compare_messages(message, message)
    assert comparison.is_duplicate


def test_cli_parser_smoke() -> None:
    parser = build_parser()
    default_args = parser.parse_args(["search", "--any", "epstein"])
    assert default_args.file == str(DEFAULT_PARQUET)

    args = parser.parse_args(["search", "--file", "emails.parquet", "--any", "epstein", "--limit", "5"])
    assert args.command == "search"
    assert args.file == "emails.parquet"
    assert args.any_terms == ["epstein"]
    assert args.limit == 5

    parity_args = parser.parse_args(["parity", "overrides", "--tables-dir", "maps", "--overrides-dir", "review/overrides"])
    assert parity_args.command == "parity"
    assert parity_args.parity_command == "overrides"

    cluster_args = parser.parse_args(
        [
            "build",
            "linked-document-clusters",
            "--file",
            "emails.parquet",
            "--cache-mode",
            "read-write",
            "--cache-dir",
            "state/cluster_cache",
            "--workers",
            "2",
        ]
    )
    assert cluster_args.cache_mode == "read-write"
    assert cluster_args.cache_dir == "state/cluster_cache"
    assert cluster_args.workers == 2


def test_default_parquet_missing_file_message_points_to_workspace(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)

    with pytest.raises(FileNotFoundError, match=r"\.workspace/data/emails\.parquet.*--file PATH"):
        CorpusConnection(DEFAULT_PARQUET)
