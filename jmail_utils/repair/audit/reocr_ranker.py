"""Rank DOJ PDF smart re-OCR candidates from split-audit CSV rows.

The split audit is row-level and intentionally noisy. This module collapses
those rows into doc-level candidates suitable for human triage before any
expensive re-OCR pilot or batch run.
"""

from __future__ import annotations

import csv
import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, TextIO

from jmail_utils.corpus.provenance import classify_source_metadata, source_registry
from jmail_utils.repair.audit.split.urls import public_jmail_thread_url
from jmail_utils.review.data.reocr import (
    load_reocr_pilot_candidate_records,
    load_reocr_source_pdf_records,
    source_pdf_lookup_key,
)

DEFAULT_SOURCE_KEYS = ("doj_epstein_files_transparency_act",)
SCORE_BUCKET_THRESHOLDS = (300, 200, 100, 75, 50, 40)
CORPUS_PRIORITY_TIER_ORDER = (
    "corpus_a_score_ge_100",
    "corpus_b_score_ge_75",
    "corpus_c_score_ge_50",
    "corpus_d_score_ge_40",
    "corpus_e_score_lt_40",
)
SOURCE_REGISTRY = source_registry()

ARTIFACT_PATTERN_WEIGHTS = {
    "key_information": 8.0,
    "this_is_email": 8.0,
    "image_is_email": 8.0,
    "image_is_not_chart": 7.0,
    "not_chart": 5.0,
    "image_contains": 5.0,
    "image_displays": 4.0,
    "context_summary": 4.0,
    "email_number_summary": 4.0,
    "topics_discussed": 4.0,
    "ocr_artifact": 2.0,
    "screenshot": 2.0,
    "visual_table": 0.75,
    "chart_word": 0.5,
    "attachment_represents": 0.5,
}

GENERATED_SUMMARY_PATTERNS = {
    "key_information",
    "this_is_email",
    "image_is_email",
    "image_is_not_chart",
    "not_chart",
    "image_contains",
    "image_displays",
}

ANALYTICAL_SUMMARY_PATTERNS = {"context_summary", "email_number_summary", "topics_discussed"}

OUTPUT_FIELDNAMES = (
    "rank",
    "doc_id",
    "score",
    "source_key",
    "source_family",
    "jmail_url",
    "corpus_priority_tier",
    "source_readiness",
    "candidate_rows",
    "possible_missing_rows",
    "high_rows",
    "medium_rows",
    "artifact_rows",
    "artifact_matches",
    "cluster_delta_rows",
    "cluster_added_links",
    "cluster_removed_links",
    "max_evidence_score",
    "max_quoted_to_lead_ratio",
    "marker_types",
    "artifact_patterns",
    "cluster_delta_reasons",
    "top_reason_codes",
    "score_reasons",
    "sample_subject",
    "sample_sender",
    "in_seed_manifest",
    "seed_tier",
    "source_pdf_url",
    "requires_mirror_lookup",
)


def _split_pipe(value: str | None) -> tuple[str, ...]:
    if not value:
        return ()
    return tuple(part.strip() for part in value.split("|") if part.strip())


def _truthy(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "y"}


def _float(value: object) -> float:
    try:
        return float(value or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _row_source(row: dict[str, str]) -> tuple[str, str]:
    """Return row provenance, inferring stale unknown values from stable metadata."""

    source_key = str(row.get("source_key", "") or "").strip()
    source_family = str(row.get("source_family", "") or "").strip()
    if source_key and source_key != "unknown":
        descriptor = SOURCE_REGISTRY.get(source_key)
        return source_key, source_family or (descriptor.family if descriptor else "")

    inferred = classify_source_metadata(
        doc_id=row.get("doc_id"),
        account_email=row.get("account_email"),
        email_drop_id=row.get("email_drop_id"),
        release_batch=row.get("release_batch"),
    )
    if inferred.source_key != "unknown":
        return inferred.source_key, inferred.family
    return source_key or inferred.source_key, source_family or inferred.family


@dataclass(frozen=True)
class SourcePdfEntry:
    doc_id: str
    source_pdf_url: str = ""
    requires_mirror_lookup: bool = True


@dataclass
class SeedManifestEntry:
    doc_id: str
    tier: str = ""
    source_pdf_url: str = ""
    requires_mirror_lookup: bool = False


@dataclass
class _DocAccumulator:
    doc_id: str
    source_key: str = ""
    source_family: str = ""
    jmail_url: str = ""
    sample_subject: str = ""
    sample_sender: str = ""
    candidate_rows: int = 0
    possible_missing_rows: int = 0
    high_rows: int = 0
    medium_rows: int = 0
    artifact_rows: int = 0
    artifact_matches: int = 0
    artifact_score: float = 0.0
    cluster_delta_rows: int = 0
    cluster_added_links: int = 0
    cluster_removed_links: int = 0
    max_evidence_score: float = 0.0
    max_quoted_to_lead_ratio: float = 0.0
    marker_types: Counter[str] = field(default_factory=Counter)
    artifact_patterns: Counter[str] = field(default_factory=Counter)
    cluster_delta_reasons: Counter[str] = field(default_factory=Counter)
    reason_codes: Counter[str] = field(default_factory=Counter)
    score_reasons: Counter[str] = field(default_factory=Counter)

    def add_row(self, row: dict[str, str]) -> None:
        self.candidate_rows += 1
        self.source_key = self.source_key or row.get("source_key", "")
        self.source_family = self.source_family or row.get("source_family", "")
        self.jmail_url = self.jmail_url or row.get("jmail_url", "")
        self.sample_subject = self.sample_subject or row.get("source_subject", "")
        self.sample_sender = self.sample_sender or row.get("source_sender", "")

        severity = row.get("severity", "").strip().lower()
        if severity == "high":
            self.high_rows += 1
        elif severity == "medium":
            self.medium_rows += 1

        if _truthy(row.get("possible_missing_split")):
            self.possible_missing_rows += 1

        self.max_evidence_score = max(self.max_evidence_score, _float(row.get("evidence_score")))
        self.max_quoted_to_lead_ratio = max(self.max_quoted_to_lead_ratio, _float(row.get("source_quoted_to_lead_ratio")))

        marker_type = row.get("marker_type", "").strip()
        if marker_type:
            self.marker_types[marker_type] += 1

        reason_codes = _split_pipe(row.get("reason_codes"))
        self.reason_codes.update(reason_codes)
        self._record_score_reasons(row, reason_codes, severity)

    def add_artifact_row(self, row: dict[str, str]) -> None:
        self.artifact_rows += 1
        self.source_key = self.source_key or row.get("source_key", "")
        self.source_family = self.source_family or row.get("source_family", "")
        self.jmail_url = self.jmail_url or public_jmail_thread_url(self.doc_id)

        pattern = row.get("pattern", "").strip()
        match_count = max(1, int(_float(row.get("match_count") or 1)))
        self.artifact_matches += match_count
        if pattern:
            self.artifact_patterns[pattern] += match_count
            weight = ARTIFACT_PATTERN_WEIGHTS.get(pattern, 1.0)
            self.artifact_score += weight * match_count
            self._record_artifact_score_reasons(pattern, match_count)

        lead_tokens = _float(row.get("lead_tokens"))
        quoted_tokens = _float(row.get("quoted_tokens"))
        if quoted_tokens:
            ratio = quoted_tokens if lead_tokens <= 0 else quoted_tokens / lead_tokens
            self.max_quoted_to_lead_ratio = max(self.max_quoted_to_lead_ratio, ratio)

    def add_cluster_delta_row(self, row: dict[str, str]) -> None:
        self.cluster_delta_rows += 1
        self.source_key = self.source_key or row.get("source_key", "")
        self.source_family = self.source_family or row.get("source_family", "")
        self.jmail_url = self.jmail_url or public_jmail_thread_url(self.doc_id)

        added_count = int(_float(row.get("added_linked_doc_count")))
        removed_count = int(_float(row.get("removed_linked_doc_count")))
        self.cluster_added_links += added_count
        self.cluster_removed_links += removed_count

        added_reasons = _split_pipe(row.get("added_reasons"))
        removed_reasons = _split_pipe(row.get("removed_reasons"))
        self.cluster_delta_reasons.update(added_reasons)
        self.cluster_delta_reasons.update(removed_reasons)
        if added_count:
            self.score_reasons["linked_cluster_added"] += added_count
        if removed_count:
            self.score_reasons["linked_cluster_removed"] += removed_count
        if any("generated" in reason for reason in added_reasons + removed_reasons):
            self.score_reasons["generated_cleanup_cluster_delta"] += 1

    def _record_artifact_score_reasons(self, pattern: str, count: int) -> None:
        if pattern in GENERATED_SUMMARY_PATTERNS:
            self.score_reasons["generated_summary_residue"] += count
        elif pattern in ANALYTICAL_SUMMARY_PATTERNS:
            self.score_reasons["analytical_summary_residue"] += count
        elif pattern in {"visual_table", "chart_word", "screenshot"}:
            self.score_reasons["visual_or_chart_residue"] += count
        elif pattern == "attachment_represents":
            self.score_reasons["attachment_artifact_phrase"] += count
        else:
            self.score_reasons["artifact_residue"] += count

    def _record_score_reasons(self, row: dict[str, str], reason_codes: tuple[str, ...], severity: str) -> None:
        if _truthy(row.get("possible_missing_split")):
            self.score_reasons["possible_missing_split"] += 1
        if severity == "high":
            self.score_reasons["high_severity"] += 1
        if "likely_missing_split_no_cluster_match" in reason_codes:
            self.score_reasons["no_cluster_match"] += 1
        if "explicit_original_message_marker" in reason_codes or "explicit_forward_marker" in reason_codes:
            self.score_reasons["explicit_forward_or_original"] += 1
        if "compact_header_block" in reason_codes or "multiple_header_blocks" in reason_codes:
            self.score_reasons["header_structure"] += 1
        if "gmail_on_wrote_marker" in reason_codes:
            self.score_reasons["on_wrote_boundary"] += 1
        if "redacted_sender_on_wrote_marker" in reason_codes:
            self.score_reasons["redacted_boundary"] += 1
        if "line_continued_on_wrote_marker" in reason_codes or "inline_ocr_on_wrote_marker" in reason_codes:
            self.score_reasons["ocr_damaged_boundary"] += 1
        if "source_high_quoted_burden" in reason_codes:
            self.score_reasons["high_quoted_burden"] += 1
        if "possibly_already_split_same_doc" in reason_codes or "possibly_already_split_same_cluster" in reason_codes:
            self.score_reasons["possible_existing_split"] += 1
        if _truthy(row.get("likely_already_split")) or _truthy(row.get("likely_split_elsewhere_in_cluster")):
            self.score_reasons["likely_already_split"] += 1

    def score(self, seed: SeedManifestEntry | None = None, source_pdf: SourcePdfEntry | None = None) -> float:
        score = 0.0
        score += self.possible_missing_rows * 8.0
        score += self.high_rows * 4.0
        score += self.medium_rows * 1.5
        score += min(self.candidate_rows, 20) * 0.5
        score += min(self.artifact_score, 60.0)
        score += min(self.artifact_rows, 10) * 0.5
        # Cluster deltas are curated before/after comparisons, not generic evidence.
        # One changed membership row should be enough to surface the doc for review.
        score += min(self.cluster_delta_rows, 10) * 40.0
        score += min((self.cluster_added_links * 2.0) + (self.cluster_removed_links * 1.0), 40.0)
        score += min(self.max_evidence_score, 10.0)
        score += min(self.max_quoted_to_lead_ratio, 50.0) * 0.08

        score += self.score_reasons["no_cluster_match"] * 2.0
        score += self.score_reasons["explicit_forward_or_original"] * 2.0
        score += self.score_reasons["header_structure"] * 1.5
        score += self.score_reasons["redacted_boundary"] * 1.5
        score += self.score_reasons["ocr_damaged_boundary"] * 1.5
        score += self.score_reasons["high_quoted_burden"] * 1.0

        score -= self.score_reasons["possible_existing_split"] * 3.0
        score -= self.score_reasons["likely_already_split"] * 6.0

        if seed is not None:
            score += 5.0
            if seed.tier == "tier1":
                score += 3.0
        if source_pdf is not None and source_pdf.source_pdf_url:
            score += 1.0
        return max(score, 0.0)


@dataclass(frozen=True)
class RankedReocrCandidate:
    doc_id: str
    score: float
    source_key: str
    source_family: str
    jmail_url: str
    candidate_rows: int
    possible_missing_rows: int
    high_rows: int
    medium_rows: int
    artifact_rows: int
    artifact_matches: int
    cluster_delta_rows: int
    cluster_added_links: int
    cluster_removed_links: int
    max_evidence_score: float
    max_quoted_to_lead_ratio: float
    marker_types: tuple[str, ...]
    artifact_patterns: tuple[str, ...]
    cluster_delta_reasons: tuple[str, ...]
    top_reason_codes: tuple[str, ...]
    score_reasons: tuple[str, ...]
    sample_subject: str
    sample_sender: str
    in_seed_manifest: bool
    seed_tier: str
    source_pdf_url: str
    requires_mirror_lookup: bool
    corpus_priority_tier: str
    source_readiness: str

    def to_csv_row(self, rank: int) -> dict[str, object]:
        return {
            "rank": rank,
            "doc_id": self.doc_id,
            "score": round(self.score, 3),
            "source_key": self.source_key,
            "source_family": self.source_family,
            "jmail_url": self.jmail_url,
            "corpus_priority_tier": self.corpus_priority_tier,
            "source_readiness": self.source_readiness,
            "candidate_rows": self.candidate_rows,
            "possible_missing_rows": self.possible_missing_rows,
            "high_rows": self.high_rows,
            "medium_rows": self.medium_rows,
            "artifact_rows": self.artifact_rows,
            "artifact_matches": self.artifact_matches,
            "cluster_delta_rows": self.cluster_delta_rows,
            "cluster_added_links": self.cluster_added_links,
            "cluster_removed_links": self.cluster_removed_links,
            "max_evidence_score": round(self.max_evidence_score, 3),
            "max_quoted_to_lead_ratio": round(self.max_quoted_to_lead_ratio, 3),
            "marker_types": " | ".join(self.marker_types),
            "artifact_patterns": " | ".join(self.artifact_patterns),
            "cluster_delta_reasons": " | ".join(self.cluster_delta_reasons),
            "top_reason_codes": " | ".join(self.top_reason_codes),
            "score_reasons": " | ".join(self.score_reasons),
            "sample_subject": self.sample_subject,
            "sample_sender": self.sample_sender,
            "in_seed_manifest": self.in_seed_manifest,
            "seed_tier": self.seed_tier,
            "source_pdf_url": self.source_pdf_url,
            "requires_mirror_lookup": self.requires_mirror_lookup,
        }


def load_seed_manifest(path: Path | None) -> dict[str, SeedManifestEntry]:
    if path is None:
        return {}
    if path.suffix.lower() == ".jsonl":
        return {
            str(record["doc_id"]): SeedManifestEntry(
                doc_id=str(record["doc_id"]),
                tier=str(record.get("tier", "")),
                source_pdf_url=str(record.get("source_pdf_url", "")),
                requires_mirror_lookup=bool(record.get("requires_mirror_lookup")),
            )
            for record in load_reocr_pilot_candidate_records(path)
            if record.get("doc_id")
        }
    with path.open(newline="", encoding="utf-8") as handle:
        rows = csv.DictReader(handle)
        return {
            row["doc_id"]: SeedManifestEntry(
                doc_id=row["doc_id"],
                tier=row.get("tier", ""),
                source_pdf_url=row.get("source_pdf_url", ""),
                requires_mirror_lookup=_truthy(row.get("requires_mirror_lookup")),
            )
            for row in rows
            if row.get("doc_id")
        }


def load_source_pdf_map(paths: Iterable[Path]) -> dict[str, SourcePdfEntry]:
    entries: dict[str, SourcePdfEntry] = {}
    for path in paths:
        if path.suffix.lower() == ".jsonl":
            for record in load_reocr_source_pdf_records(path):
                doc_id = str(record.get("doc_id", "") or "").strip()
                if not doc_id:
                    continue
                source_pdf_url = str(record.get("source_pdf_url", "") or "").strip()
                requires_mirror_lookup = bool(record.get("requires_mirror_lookup")) or not bool(source_pdf_url)
                key = str(record.get("lookup_key") or source_pdf_lookup_key(doc_id))
                current = entries.get(key)
                if current is None or (source_pdf_url and not current.source_pdf_url):
                    entries[key] = SourcePdfEntry(
                        doc_id=doc_id,
                        source_pdf_url=source_pdf_url,
                        requires_mirror_lookup=requires_mirror_lookup,
                    )
            continue
        with path.open(newline="", encoding="utf-8") as handle:
            rows = csv.DictReader(handle)
            for row in rows:
                doc_id = str(row.get("doc_id", "") or "").strip()
                if not doc_id:
                    continue
                source_pdf_url = str(
                    row.get("source_pdf_url") or row.get("pdf_url") or row.get("url") or ""
                ).strip()
                requires_mirror_lookup = _truthy(row.get("requires_mirror_lookup"))
                if not source_pdf_url and "requires_mirror_lookup" not in row:
                    requires_mirror_lookup = True
                key = source_pdf_lookup_key(doc_id)
                current = entries.get(key)
                if current is None or (source_pdf_url and not current.source_pdf_url):
                    entries[key] = SourcePdfEntry(
                        doc_id=doc_id,
                        source_pdf_url=source_pdf_url,
                        requires_mirror_lookup=requires_mirror_lookup or not source_pdf_url,
                    )
    return entries


def rank_reocr_candidates(
    audit_csv_paths: Iterable[Path],
    *,
    artifact_csv_paths: Iterable[Path] = (),
    cluster_delta_csv_paths: Iterable[Path] = (),
    seed_manifest: dict[str, SeedManifestEntry] | None = None,
    source_pdf_map: dict[str, SourcePdfEntry] | None = None,
    source_keys: tuple[str, ...] = DEFAULT_SOURCE_KEYS,
    include_unknown_source: bool = False,
) -> list[RankedReocrCandidate]:
    seeds = seed_manifest or {}
    source_pdfs = source_pdf_map or {}
    accumulators: dict[str, _DocAccumulator] = {}
    source_key_set = set(source_keys)

    for path in audit_csv_paths:
        with path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                source_key, source_family = _row_source(row)
                if source_key_set and source_key not in source_key_set:
                    if not (include_unknown_source and source_key in {"", "unknown"}):
                        continue
                doc_id = row.get("doc_id", "")
                if not doc_id:
                    continue
                row["source_key"] = source_key
                row["source_family"] = source_family
                accumulators.setdefault(doc_id, _DocAccumulator(doc_id=doc_id)).add_row(row)

    for path in artifact_csv_paths:
        with path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                source_key, source_family = _row_source(row)
                if source_key_set and source_key not in source_key_set:
                    if not (include_unknown_source and source_key in {"", "unknown"}):
                        continue
                doc_id = row.get("doc_id", "")
                if not doc_id:
                    continue
                row["source_key"] = source_key
                row["source_family"] = source_family
                accumulators.setdefault(doc_id, _DocAccumulator(doc_id=doc_id)).add_artifact_row(row)

    for path in cluster_delta_csv_paths:
        with path.open(newline="", encoding="utf-8") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                source_key, source_family = _row_source(row)
                if source_key_set and source_key not in source_key_set:
                    if not (include_unknown_source and source_key in {"", "unknown"}):
                        continue
                doc_id = row.get("doc_id", "")
                if not doc_id:
                    continue
                row["source_key"] = source_key
                row["source_family"] = source_family
                accumulators.setdefault(doc_id, _DocAccumulator(doc_id=doc_id)).add_cluster_delta_row(row)

    ranked = [
        _ranked_from_accumulator(
            accumulator,
            seeds.get(doc_id),
            _source_pdf_for_candidate(doc_id, seeds.get(doc_id), source_pdfs),
        )
        for doc_id, accumulator in accumulators.items()
    ]
    return sorted(
        ranked,
        key=lambda item: (
            -item.score,
            -item.possible_missing_rows,
            -item.high_rows,
            -item.candidate_rows,
            item.doc_id,
        ),
    )


def _source_pdf_for_candidate(
    doc_id: str,
    seed: SeedManifestEntry | None,
    source_pdfs: dict[str, SourcePdfEntry],
) -> SourcePdfEntry:
    if seed is not None and seed.source_pdf_url:
        return SourcePdfEntry(
            doc_id=seed.doc_id,
            source_pdf_url=seed.source_pdf_url,
            requires_mirror_lookup=seed.requires_mirror_lookup,
        )
    mapped = source_pdfs.get(source_pdf_lookup_key(doc_id))
    if mapped is not None:
        return mapped
    if seed is not None:
        return SourcePdfEntry(
            doc_id=seed.doc_id,
            source_pdf_url=seed.source_pdf_url,
            requires_mirror_lookup=seed.requires_mirror_lookup or not seed.source_pdf_url,
        )
    return SourcePdfEntry(doc_id=doc_id, requires_mirror_lookup=True)


def _ranked_from_accumulator(
    accumulator: _DocAccumulator,
    seed: SeedManifestEntry | None,
    source_pdf: SourcePdfEntry,
) -> RankedReocrCandidate:
    score = accumulator.score(seed, source_pdf)
    return RankedReocrCandidate(
        doc_id=accumulator.doc_id,
        score=score,
        source_key=accumulator.source_key,
        source_family=accumulator.source_family,
        jmail_url=accumulator.jmail_url,
        candidate_rows=accumulator.candidate_rows,
        possible_missing_rows=accumulator.possible_missing_rows,
        high_rows=accumulator.high_rows,
        medium_rows=accumulator.medium_rows,
        artifact_rows=accumulator.artifact_rows,
        artifact_matches=accumulator.artifact_matches,
        cluster_delta_rows=accumulator.cluster_delta_rows,
        cluster_added_links=accumulator.cluster_added_links,
        cluster_removed_links=accumulator.cluster_removed_links,
        max_evidence_score=accumulator.max_evidence_score,
        max_quoted_to_lead_ratio=accumulator.max_quoted_to_lead_ratio,
        marker_types=tuple(marker for marker, _ in accumulator.marker_types.most_common(8)),
        artifact_patterns=tuple(pattern for pattern, _ in accumulator.artifact_patterns.most_common(8)),
        cluster_delta_reasons=tuple(reason for reason, _ in accumulator.cluster_delta_reasons.most_common(8)),
        top_reason_codes=tuple(reason for reason, _ in accumulator.reason_codes.most_common(12)),
        score_reasons=tuple(reason for reason, _ in accumulator.score_reasons.most_common(12)),
        sample_subject=accumulator.sample_subject,
        sample_sender=accumulator.sample_sender,
        in_seed_manifest=seed is not None,
        seed_tier=seed.tier if seed else "",
        source_pdf_url=source_pdf.source_pdf_url,
        requires_mirror_lookup=source_pdf.requires_mirror_lookup,
        corpus_priority_tier=corpus_priority_tier(score),
        source_readiness=source_readiness(source_pdf),
    )


def write_ranked_candidates(candidates: Iterable[RankedReocrCandidate], path: Path, *, limit: int | None = None) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_FIELDNAMES)
        writer.writeheader()
        for rank, candidate in enumerate(candidates, start=1):
            if limit is not None and count >= limit:
                break
            writer.writerow(candidate.to_csv_row(rank))
            count += 1
    return count


def _score_bucket_counts(candidates: list[RankedReocrCandidate]) -> dict[str, int]:
    return {
        f">={threshold}": sum(1 for candidate in candidates if candidate.score >= threshold)
        for threshold in SCORE_BUCKET_THRESHOLDS
    }


def _source_readiness_by_corpus_tier(candidates: list[RankedReocrCandidate]) -> dict[str, dict[str, int]]:
    by_tier: dict[str, Counter[str]] = {}
    for candidate in candidates:
        by_tier.setdefault(candidate.corpus_priority_tier, Counter())[candidate.source_readiness] += 1

    ordered_tiers = [tier for tier in CORPUS_PRIORITY_TIER_ORDER if tier in by_tier]
    ordered_tiers.extend(sorted(tier for tier in by_tier if tier not in CORPUS_PRIORITY_TIER_ORDER))
    return {tier: dict(by_tier[tier].most_common()) for tier in ordered_tiers}


def corpus_priority_tier(score: float) -> str:
    if score >= 100.0:
        return "corpus_a_score_ge_100"
    if score >= 75.0:
        return "corpus_b_score_ge_75"
    if score >= 50.0:
        return "corpus_c_score_ge_50"
    if score >= 40.0:
        return "corpus_d_score_ge_40"
    return "corpus_e_score_lt_40"


def source_readiness(source_pdf: SourcePdfEntry) -> str:
    if source_pdf.source_pdf_url:
        return "source_pdf_known"
    return "mirror_lookup_needed"


def summarize_candidates(candidates: list[RankedReocrCandidate], *, written_count: int | None = None) -> dict[str, object]:
    source_keys = Counter(candidate.source_key for candidate in candidates)
    seed_tiers = Counter(candidate.seed_tier or "not_seeded" for candidate in candidates)
    effective_written_count = written_count if written_count is not None else len(candidates)
    written_candidates = candidates[:effective_written_count]
    corpus_tiers = Counter(candidate.corpus_priority_tier for candidate in candidates)
    written_corpus_tiers = Counter(candidate.corpus_priority_tier for candidate in written_candidates)
    source_readiness_counts = Counter(candidate.source_readiness for candidate in candidates)
    written_source_readiness_counts = Counter(candidate.source_readiness for candidate in written_candidates)
    return {
        "candidate_docs": len(candidates),
        "written_docs": effective_written_count,
        "possible_missing_rows": sum(candidate.possible_missing_rows for candidate in candidates),
        "high_rows": sum(candidate.high_rows for candidate in candidates),
        "medium_rows": sum(candidate.medium_rows for candidate in candidates),
        "artifact_rows": sum(candidate.artifact_rows for candidate in candidates),
        "artifact_matches": sum(candidate.artifact_matches for candidate in candidates),
        "artifact_docs": sum(1 for candidate in candidates if candidate.artifact_rows),
        "cluster_delta_rows": sum(candidate.cluster_delta_rows for candidate in candidates),
        "cluster_delta_docs": sum(1 for candidate in candidates if candidate.cluster_delta_rows),
        "cluster_added_links": sum(candidate.cluster_added_links for candidate in candidates),
        "cluster_removed_links": sum(candidate.cluster_removed_links for candidate in candidates),
        "seeded_docs": sum(1 for candidate in candidates if candidate.in_seed_manifest),
        "source_pdf_docs": sum(1 for candidate in candidates if candidate.source_pdf_url),
        "requires_mirror_lookup_docs": sum(1 for candidate in candidates if candidate.requires_mirror_lookup),
        "score_buckets": _score_bucket_counts(candidates),
        "written_score_buckets": _score_bucket_counts(written_candidates),
        "written_source_pdf_docs": sum(1 for candidate in written_candidates if candidate.source_pdf_url),
        "written_requires_mirror_lookup_docs": sum(
            1 for candidate in written_candidates if candidate.requires_mirror_lookup
        ),
        "written_cluster_delta_docs": sum(1 for candidate in written_candidates if candidate.cluster_delta_rows),
        "source_keys": dict(source_keys.most_common()),
        "seed_tiers": dict(seed_tiers.most_common()),
        "corpus_priority_tiers": dict(corpus_tiers.most_common()),
        "written_corpus_priority_tiers": dict(written_corpus_tiers.most_common()),
        "source_readiness": dict(source_readiness_counts.most_common()),
        "written_source_readiness": dict(written_source_readiness_counts.most_common()),
        "source_readiness_by_corpus_priority_tier": _source_readiness_by_corpus_tier(candidates),
        "written_source_readiness_by_corpus_priority_tier": _source_readiness_by_corpus_tier(written_candidates),
        "top_docs": [
            {
                "doc_id": candidate.doc_id,
                "score": round(candidate.score, 3),
                "corpus_priority_tier": candidate.corpus_priority_tier,
                "source_readiness": candidate.source_readiness,
                "possible_missing_rows": candidate.possible_missing_rows,
                "high_rows": candidate.high_rows,
                "candidate_rows": candidate.candidate_rows,
                "artifact_rows": candidate.artifact_rows,
                "cluster_delta_rows": candidate.cluster_delta_rows,
                "cluster_added_links": candidate.cluster_added_links,
                "cluster_removed_links": candidate.cluster_removed_links,
                "artifact_patterns": list(candidate.artifact_patterns),
                "cluster_delta_reasons": list(candidate.cluster_delta_reasons),
                "score_reasons": list(candidate.score_reasons),
                "source_pdf_url": candidate.source_pdf_url,
                "requires_mirror_lookup": candidate.requires_mirror_lookup,
            }
            for candidate in candidates[:20]
        ],
    }


def write_summary(summary: dict[str, object], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_summary_to_handle(summary: dict[str, object], handle: TextIO) -> None:
    json.dump(summary, handle, ensure_ascii=False, indent=2)
    handle.write("\n")
