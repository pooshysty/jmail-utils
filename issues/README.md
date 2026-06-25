# Issues

This directory holds open issues, regressions, data-quality problems, regression risks, and implementation notes tied to concrete unresolved problems.

Durable operating instructions belong in `../docs/`. Resolved root-cause reports, completed implementation prompts, and historical run logs should be deleted after their durable lessons have been migrated into docs or tests.

Do not add tracked CSV queues or manifests here. Issue work that needs durable reviewed decisions should use JSONL or another typed store; CSV should stay a temporary local import/export surface.

For the repo-wide artifact classes and target reviewed-data flow, see [`../docs/artifact-taxonomy.md`](../docs/artifact-taxonomy.md).

## Open issue index

| File | Type | Status / why it remains here |
|---|---|---|
| `hallucinated_addresses.md` | Data-quality issue | Open / diagnostic audit and review-list hook added. Tracks hallucinated mailbox domains created by OCR/reconstruction workflows and the source-verification guardrail needed before entity-map ingestion/search expansion. |
| `eml_parser_issues.md` | EML parser / grouped-thread body issue | Open. Tracks pure/synthetic EML cases where grouping may be correct but quoted or nested body content remains duplicated, and raw-EML download routes may hide per-message source artifacts. |
| `mixed_thread_ddos_docs.md` | Data-quality / clustering guardrail issue | Open / core guardrails implemented. Documents mixed DDOS source documents; loading, source-summary, sanitation, and clustering tests now preserve/report/explode them, while validation-specific exclusion remains a follow-up. |
| `cluster_runtime_iteration_refactor_spec.md` | Clustering performance / refactor spec | Open / implementation spec. Replaces the completed streaming-membership spec with a layered cache, deterministic parallelism, pair-feature replay, and eval/label snapshot plan for faster clustering iteration without freezing today's methodology. |
| `canonicalization_strategy_intuitions_2026_05_29.md` | Strategy reference | Open / conceptual reference. Summarizes the broad discoveries from the canonicalization pass so future work is not framed as a black-box rule pile; operational Re-OCR details live in `reocr_strategy_handoff_2026_05_29.md`. |
| `reocr_strategy_handoff_2026_05_29.md` | Strategy handoff | Open / start here for Re-OCR. Consolidates the manager/new-agent handoff, DOJ-only source-check rules, structured extraction contract, ranker state, evaluation gates, and pilot next step. |
| `search_parity_remaining_matrix.md` | Search benchmark issue | Open / benchmark curation needed. Old parity framing has been reduced to deterministic ordering plus a small representative search snapshot; future work should add source-backed benchmark cases only when needed. |
| `smart_reocr_corpus_wide_ranking_gap_2026_05_29.md` | Strategy / ranking task | Open. Clarifies that the 46-row manifest is only a pilot seed and records current corpus-wide ranker scale, mirror-lookup gaps, and tier-calibration work. |
| `smart_reocr_pilot_candidates_2026_05_29.md` | Strategy / pilot queue | Open. Lists Tier 1/Tier 2 DOJ PDF pilot candidates, controls, and explicit Yahoo/Ehud EML out-of-scope rows. |
| `unsplit_or_improperly_split_documents.md` | Body repair / canonicalization issue | Open / source-artifact detection implemented for normalization; sidecar and split repair remain open. Separates source-marker leakage from true embedded-message splitting and records the remaining repair contract. |
| `unsplit_review_feedback_2026_05_01.md` | Body-repair review reference | Open / historical reference. Captures browser-reviewed context for sampled unsplit candidates. The durable machine-readable labels have been imported to `../review/labels/split_boundary.jsonl`; keep this Markdown for explanation and issue routing. |

## Triage rule

Keep a file here only when it describes an unresolved defect, data-quality problem, regression risk, or implementation task with concrete examples and a way to address it.

Move or delete files when:

- the issue has been implemented and the remaining content is only historical run output;
- the content is a general workflow or command reference that belongs in `../docs/`;
- the lasting lesson is better captured as a regression test, module docstring, or short development invariant.
