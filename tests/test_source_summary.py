from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

duckdb = pytest.importorskip("duckdb")

from jmail_utils.cli.commands.audit import _cmd_audit_source_summary
from jmail_utils.cli.parser import build_parser
from jmail_utils.corpus.connection import CorpusConnection
from jmail_utils.corpus.source_summary import review_sample_rows, summarize_sources


def _write_source_summary_parquet(path: Path) -> None:
    con = duckdb.connect()
    path_sql = path.as_posix().replace("'", "''")
    con.execute(
        f"""
        COPY (
            SELECT * FROM (
                VALUES
                    ('row-efta-1', 'EFTA00000001', 0, 'A Sender', 'EFTA subject', '[]', '[]', '[]', '2015-01-01T00:00:00.000Z', 'body', '', 0, '', '', '', FALSE, 1, FALSE, ''),
                    ('row-efta-2', 'EFTA00000001', 1, 'A Sender', 'EFTA subject', '[]', '[]', '[]', '2015-01-01T00:01:00.000Z', 'body', '', 0, '', '', '', FALSE, 1, FALSE, ''),
                    ('row-house', 'HOUSE_OVERSIGHT_0001', 0, 'House Sender', 'House subject', '[]', '[]', '[]', '2016-01-01T00:00:00.000Z', 'body', '', 0, '', '', '', FALSE, 1, FALSE, ''),
                    ('row-yahoo', 'yahoo-doc', 0, 'Yahoo Sender', 'Yahoo subject', '[]', '[]', '[]', '2008-01-01T00:00:00.000Z', 'body', '', 0, 'jeeproject@yahoo.com', 'yahoo_2', 'Inbox', FALSE, 1, FALSE, ''),
                    ('row-ehud', 'ehud-doc', 0, 'Ehud Sender', 'Ehud subject', '[]', '[]', '[]', '2013-01-01T00:00:00.000Z', 'body', '', 0, 'ehbarak1@gmail.com', 'ehud_ddos_dropsite_1', 'Inbox', FALSE, 1, FALSE, ''),
                    ('row-mixed-yahoo', 'mixed-ddos-doc', 0, 'Mixed Yahoo Sender', 'Mixed Yahoo subject', '[]', '[]', '[]', '2008-01-02T00:00:00.000Z', 'body', '', 0, 'jeeproject@yahoo.com', 'yahoo_2', 'Inbox', FALSE, 1, FALSE, ''),
                    ('row-mixed-ehud', 'mixed-ddos-doc', 0, 'Mixed Ehud Sender', 'Mixed Ehud subject', '[]', '[]', '[]', '2013-01-02T00:00:00.000Z', 'body', '', 0, 'ehbarak1@gmail.com', 'ehud_ddos_dropsite_1', 'Inbox', FALSE, 1, FALSE, ''),
                    ('row-unknown', 'unknown-doc', 0, 'Unknown Sender', 'Unknown subject', '[]', '[]', '[]', '2017-01-01T00:00:00.000Z', 'body', '', 0, '', '', '', FALSE, 1, FALSE, '')
            ) AS t(
                id,
                doc_id,
                message_index,
                sender,
                subject,
                to_recipients,
                cc_recipients,
                bcc_recipients,
                sent_at,
                content_markdown,
                content_html,
                attachments,
                account_email,
                email_drop_id,
                folder_path,
                is_promotional,
                release_batch,
                epstein_is_sender,
                all_participants
            )
        ) TO '{path_sql}' (FORMAT 'parquet')
        """
    )


def test_source_summary_counts_source_families_and_doc_shapes(tmp_path: Path) -> None:
    parquet_path = tmp_path / "sources.parquet"
    _write_source_summary_parquet(parquet_path)

    connection = CorpusConnection(parquet_path)
    try:
        by_source = {row.source_key: row for row in summarize_sources(connection)}
    finally:
        connection.close()

    assert by_source["doj_epstein_files_transparency_act"].row_count == 2
    assert by_source["doj_epstein_files_transparency_act"].doc_count == 1
    assert by_source["doj_epstein_files_transparency_act"].multi_row_doc_count == 1
    assert by_source["doj_epstein_files_transparency_act"].max_rows_per_doc == 2
    assert by_source["house_oversight_release"].is_official_release is True
    assert by_source["jeeproject_yahoo_leak"].is_leak is True
    assert by_source["ehud_barak_reconstructed_leak"].is_reconstructed_email is True
    assert by_source["mixed_provenance"].row_count == 2
    assert by_source["mixed_provenance"].doc_count == 1
    assert by_source["mixed_provenance"].multi_row_doc_count == 1
    assert by_source["unknown"].doc_shape_is_trustworthy is False


def test_source_summary_review_samples_include_shape_and_jmail_url(tmp_path: Path) -> None:
    parquet_path = tmp_path / "sources.parquet"
    _write_source_summary_parquet(parquet_path)

    connection = CorpusConnection(parquet_path)
    try:
        samples = review_sample_rows(connection, sample_size=1)
    finally:
        connection.close()

    efta_samples = [row for row in samples if row.source_key == "doj_epstein_files_transparency_act"]
    assert {row.sample_kind for row in efta_samples} == {"source_first", "multi_row", "largest_doc"}
    assert all(row.doc_id == "EFTA00000001" for row in efta_samples)
    assert all(row.jmail_url == "https://jmail.world/thread/EFTA00000001?view=inbox" for row in efta_samples)
    assert efta_samples[0].sample_subject == "EFTA subject"

    mixed_samples = [row for row in samples if row.source_key == "mixed_provenance"]
    assert {row.sample_kind for row in mixed_samples} == {"source_first", "multi_row", "largest_doc"}
    assert all(row.row_source_keys == "ehud_barak_reconstructed_leak | jeeproject_yahoo_leak" for row in mixed_samples)


def test_source_summary_parser_smoke() -> None:
    args = build_parser().parse_args(
        [
            "audit",
            "source-summary",
            "--file",
            "emails.parquet",
            "--sample-size",
            "2",
            "--samples-out",
            "reports/source_samples.csv",
        ]
    )

    assert args.command == "audit"
    assert args.audit_command == "source-summary"
    assert args.sample_size == 2
    assert args.samples_out == "reports/source_samples.csv"


def test_source_summary_command_stdout_is_json_when_no_json_output_path(tmp_path: Path, capsys) -> None:
    parquet_path = tmp_path / "sources.parquet"
    samples_path = tmp_path / "samples.csv"
    _write_source_summary_parquet(parquet_path)

    result = _cmd_audit_source_summary(
        argparse.Namespace(
            file=str(parquet_path),
            db=None,
            out=None,
            samples_out=str(samples_path),
            sample_size=1,
        )
    )

    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert result == 0
    assert payload["source_count"] == 6
    assert "source_review_samples_csv" not in captured.out
    assert "source_review_samples_csv" in captured.err
    assert samples_path.exists()
