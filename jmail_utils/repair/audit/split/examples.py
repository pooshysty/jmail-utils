"""Markdown example bucket generation for split-audit review."""

from __future__ import annotations

from pathlib import Path
from typing import Mapping, Sequence

from jmail_utils.core.artifacts import pipe_join
from jmail_utils.corpus.provenance import SourceDescriptor

from jmail_utils.repair.audit.split.models import NestedMessageAuditRow
from jmail_utils.repair.audit.split.urls import _datetime_to_text, public_jmail_thread_id, public_jmail_thread_url

def _collect_example_row(
    buckets: dict[tuple[str, str], list[NestedMessageAuditRow]],
    row: NestedMessageAuditRow,
    *,
    examples_per_bucket: int,
    examples_per_source: int,
) -> None:
    for bucket in _example_bucket_names(row):
        key = (row.source_key or "unknown", bucket)
        values = buckets.setdefault(key, [])
        limit = min(examples_per_bucket, examples_per_source)
        if len(values) < limit:
            values.append(row)


def _example_bucket_names(row: NestedMessageAuditRow) -> tuple[str, ...]:
    names: list[str] = []
    if row.likely_already_split:
        names.append("same-doc already split")
    if row.likely_split_elsewhere_in_cluster:
        names.append("matched elsewhere in linked cluster")
    if row.possible_missing_cluster_split:
        names.append("possible missing split after cluster check")
    elif row.possible_missing_split:
        names.append("possible missing split")
    if row.severity == "high":
        names.append("high severity")
    if row.marker_type.startswith("explicit_"):
        names.append("explicit forwarded/original marker")
    if row.marker_type == "gmail_on_wrote":
        names.append("gmail on-wrote marker")
    if row.marker_type == "mobile_signature_boundary":
        names.append("mobile signature only")
    if not names:
        names.append("other emitted candidates")
    return tuple(dict.fromkeys(names))


def _write_examples_markdown(
    path: Path,
    buckets: Mapping[tuple[str, str], Sequence[NestedMessageAuditRow]],
    *,
    row_count: int,
    scanned_document_count: int,
    cluster_evidence_enabled: bool,
) -> None:
    lines: list[str] = [
        "# Split audit sanity examples",
        "",
        f"Rows emitted: {row_count}",
        f"Documents scanned: {scanned_document_count}",
        f"Cluster evidence enabled: {cluster_evidence_enabled}",
        "",
        "This report intentionally includes only parsed fields, reason codes, match flags, and short snippets. It is for manual review; it does not imply any automatic split or canonical-thread repair.",
        "",
    ]
    if not buckets:
        lines.extend(["No emitted rows were available for examples.", ""])
    for source_key in sorted({key[0] for key in buckets}):
        source_rows = [row for (row_source, _bucket), rows in buckets.items() if row_source == source_key for row in rows]
        descriptor = _source_descriptor_from_rows(source_rows)
        lines.extend([
            f"## Source: {source_key}",
            "",
            f"- label: `{_md_inline(descriptor.label)}`",
            f"- family: `{_md_inline(descriptor.family)}`",
            f"- review bias: {_source_review_bias(descriptor)}",
            "",
        ])
        bucket_names = sorted(bucket for (row_source, bucket) in buckets if row_source == source_key)
        for bucket_name in bucket_names:
            rows = buckets[(source_key, bucket_name)]
            lines.extend([f"### {bucket_name}", ""])
            for index, row in enumerate(rows, 1):
                lines.extend(
                    [
                        f"#### Example {index}: {_jmail_markdown_link(row.doc_id)} row `{row.row_id or ''}` candidate {row.candidate_index}",
                        "",
                        f"- source doc_id: `{row.doc_id}`",
                        f"- source/provenance: key=`{row.source_key}` family=`{row.source_family}` account=`{_md_inline(row.account_email)}` folder=`{_md_inline(row.folder_path)}` drop=`{_md_inline(row.email_drop_id)}` release_batch=`{_md_inline(row.release_batch)}`",
                        f"- severity/score: `{row.severity}` / `{row.evidence_score}`",
                        f"- source: sender=`{_md_inline(row.source_sender)}` sent_at=`{_datetime_to_text(row.source_sent_at)}` subject=`{_md_inline(row.source_subject)}`",
                        f"- marker: `{row.marker_type}` lines `{row.line_start}-{row.line_end}`",
                        f"- parsed nested: from=`{_md_inline(row.parsed_from)}` date=`{_datetime_to_text(row.parsed_date)}` subject=`{_md_inline(row.parsed_subject)}` message_ids=`{pipe_join(row.parsed_message_ids)}`",
                        f"- reason codes: `{pipe_join(row.reason_codes)}`",
                        f"- quote/body metrics: source_lead_tokens=`{row.source_lead_in_token_count}` source_quoted_tokens=`{row.source_quoted_token_count}` quoted_to_lead=`{round(row.source_quoted_to_lead_ratio, 3)}` candidate_payload_tokens=`{row.candidate_payload_token_count}`",
                        f"- same-doc: count=`{row.same_doc_match_count}` likely_already_split=`{row.likely_already_split}` possible_missing_split=`{row.possible_missing_split}` match_rows=`{pipe_join(row.same_doc_match_row_ids)}` match_reasons=`{pipe_join(row.same_doc_match_reasons)}` best_body_overlap=`{round(row.same_doc_best_body_overlap, 3)}`",
                        f"- linked-cluster: checked=`{row.cluster_evidence_checked}` cluster=`{_md_inline(row.cluster_id)}` match_count=`{row.same_cluster_match_count}` likely_elsewhere=`{row.likely_split_elsewhere_in_cluster}` possible_missing_after_cluster=`{row.possible_missing_cluster_split}` match_docs=`{pipe_join(row.cluster_match_doc_ids)}` match_urls=`{_md_inline(_linked_jmail_urls(row.cluster_match_doc_ids))}` match_reasons=`{pipe_join(row.same_cluster_match_reasons)}` best_body_overlap=`{round(row.same_cluster_best_body_overlap, 3)}`",
                        f"- linked-cluster match rows: `{_md_inline(pipe_join(row.cluster_match_summaries))}`",
                        f"- manual review question: {_manual_review_question(row)}",
                        f"- fingerprint: `{row.body_fingerprint}`",
                        "",
                        "Before/marker snippet:",
                        "",
                        f"> {_md_quote(row.snippet_before)}",
                        "",
                        "After snippet:",
                        "",
                        f"> {_md_quote(row.snippet_after)}",
                        "",
                    ]
                )
    path.write_text("\n".join(lines), encoding="utf-8")


def _source_descriptor_from_rows(rows: Sequence[NestedMessageAuditRow]) -> SourceDescriptor:
    if rows:
        return SourceDescriptor(
            source_key=rows[0].source_key,
            label=rows[0].source_label,
            family=rows[0].source_family,
            is_official_release=rows[0].source_family == "official_release",
            is_leak=rows[0].source_family == "leak",
            is_reconstructed_email=rows[0].source_key == "ehud_barak_reconstructed_leak",
            doc_shape_is_trustworthy=rows[0].source_family == "official_release",
            reason="audit_row_source_fields",
        )
    return SourceDescriptor(
        source_key="unknown",
        label="Unknown source",
        family="unknown",
        is_official_release=False,
        is_leak=False,
        is_reconstructed_email=False,
        doc_shape_is_trustworthy=False,
        reason="no_rows",
    )


def _source_review_bias(descriptor: SourceDescriptor) -> str:
    if descriptor.source_key == "jeeproject_yahoo_leak":
        return "These examples are raw/leaked EML-derived rows; favor checking whether MIME-forwarded or quoted messages should be separate message units."
    if descriptor.source_key == "ehud_barak_reconstructed_leak":
        return "These examples are reconstructed-leak rows; verify whether the visible chain reflects real message boundaries rather than reconstruction artifacts."
    if descriptor.is_official_release:
        return "These examples are official-release/OCR-adjacent rows; verify that redaction/OCR layout has not created header-looking false positives."
    return "Verify that the candidate is a real nested message boundary and not source-specific boilerplate or formatting noise."


def _md_inline(value: object) -> str:
    return str(value or "").replace("`", "'")


def _jmail_markdown_link(doc_id: str | None) -> str:
    url = public_jmail_thread_url(doc_id)
    label = public_jmail_thread_id(doc_id)
    return f"[{_md_inline(label)}]({url})"


def _linked_jmail_urls(doc_ids: Sequence[str]) -> str:
    return pipe_join(public_jmail_thread_url(doc_id) for doc_id in doc_ids)


def _manual_review_question(row: NestedMessageAuditRow) -> str:
    source_suffix = ""
    if row.source_key in {"doj_epstein_files_transparency_act", "house_oversight_release"}:
        source_suffix = " Also check whether OCR/redaction/layout has created header-looking text that is not an email boundary."
    elif row.source_key == "jeeproject_yahoo_leak":
        source_suffix = " Also check whether this is a MIME/EML-forwarded message that should be represented as a separate parsed row."
    elif row.source_key == "ehud_barak_reconstructed_leak":
        source_suffix = " Also check whether reconstruction/layout artifacts are inflating the evidence."
    if row.likely_already_split:
        return "Confirm whether the embedded header block is already represented by the same-document match row, or deny if the match is only quote-overlap/boilerplate." + source_suffix
    if row.likely_split_elsewhere_in_cluster:
        return "Confirm whether the linked-cluster match is the same embedded message unit, or deny if the match is only the larger forwarded chain/context." + source_suffix
    if row.possible_missing_cluster_split:
        return "Confirm whether this embedded header marks a distinct email message absent as its own row in this document/linked cluster, or deny if it is just forwarded context/signature material." + source_suffix
    if row.possible_missing_split:
        return "Confirm whether this candidate should remain a possible missing split, or deny if the marker is ordinary quoted history/context." + source_suffix
    return "Confirm whether this candidate is useful review evidence, or deny if it should be downranked as low-value context." + source_suffix


def _md_quote(value: object) -> str:
    text = str(value or "").replace("\n", " / ")
    return text.replace("`", "'")

__all__ = []
