# Canonicalization Strategy Intuitions and Handoff

Status: open / handoff note.

This note exists so a manager or a new agent session can understand the broad discoveries from the canonicalization work without reading the full stream of code edits. The main conclusion is that the heuristic work has been useful, but it should be presented as a diagnostic and evaluation layer, not as the final root-cause solution.

Operational Re-OCR handoff details now live in `issues/strategy/reocr_strategy_handoff_2026_05_29.md`. Keep this file as the conceptual framing only.

## Main Conclusion

The root problem is not "we need more regexes." The root problem is that the current corpus mixes several different kinds of text into one body field:

- real current-message prose;
- quoted or forwarded email history;
- visual signature cards;
- legal disclaimers;
- attachment/header metadata;
- source/release stamps;
- model-generated OCR summaries;
- raw EML transport/MIME headers;
- parser/grouping artifacts from leak sources.

Canonicalization becomes brittle when all of those are treated as the same kind of text. The most important conceptual shift is to preserve them as separate layers before dedupe, clustering, search snippets, and split repair use them.

For DOJ/EFTA PDFs, the best next strategy is selective smart re-OCR with a strict structured extraction schema. For Yahoo/Ehud EML rows, the correct strategy is better EML parsing/body stripping, not PDF re-OCR.

## Why the Heuristic Work Still Matters

The heuristic work should not be sold as a permanent pile of special cases. Its value is that it exposed the failure taxonomy and produced regression/evaluation machinery.

Useful outcomes from the heuristic phase:

- It separated DOJ/PDF problems from Yahoo/Ehud raw EML problems.
- It proved that mirror OCR text is not enough; raw PDF visual inspection is required for DOJ judgments.
- It identified which text classes poison canonicalization: source stamps, generated summaries, visual cards, legal footers, attachments, and duplicated quote history.
- It produced before/after audit artifacts for reviewed examples, prior samples, and bounded linked-cluster builds.
- It created source-backed false-positive boundaries: do not strip ordinary prose about attachments, do not infer redacted senders, do not treat every compact header block as a missing split, and do not generalize mixed-provenance issue rows.

The handoff framing should be: these rules are probes and guardrails. They tell us what a better extraction pass must output and how to test it.

## Broad Discoveries

### 1. Source modality matters more than a universal heuristic

DOJ/EFTA rows are mostly poor OCR over rendered PDFs. Yahoo and Ehud rows are raw EML-derived records. They fail differently.

DOJ/PDF failure modes:

- OCR splits visual email boundaries across lines.
- Redactions obscure sender names.
- Visual signature cards become prose.
- Legal/source stamps leak into body text.
- Generated OCR descriptions appear as if they were visible email text.
- Attachments and inline-image metadata become body lead-ins.

EML failure modes:

- Text/plain and text/html parts duplicate the same content.
- Attached RFC messages bring transport headers into the body.
- Yahoo/AOL promotional tails and legal notices remain in quoted text.
- Grouped thread documents can contain many already-split rows, each with deep quoted history.
- Quote-prefixed `>-----Original Message-----` markers often represent retained history, not new current-message splits.

Implication: a single canonicalization heuristic cannot safely solve both. Keep DOJ smart re-OCR and EML parsing as separate workstreams.

### 2. OCR cleanup is often a layout reconstruction problem

Several important DOJ failures only became clear after visually inspecting raw PDFs:

- `EFTA01268347` showed a real redacted `On Jan 15, 2019 ... wrote:` boundary that parquet split across lines.
- `EFTA01786636` showed multiple real reply boundaries damaged into mailto/redaction fragments and `wro e:` variants.
- `EFTA01268391`, `EFTA01345535`, and related DB/TD examples showed visual signature cards that parquet treated as body text.
- Vol 9 examples such as `EFTA00067504`, `EFTA00040778`, and `EFTA00066935` showed generated `Key Information` or `This image is not a chart` scaffolding that was not visible body prose.

Implication: if the raw image has layout that the parquet OCR destroyed, more body-string heuristics have diminishing returns. A multimodal extraction pass can directly recover the layout.

### 3. Generated OCR summaries are a distinct contamination class

The corpus contains text that looks like it came from a prior image-to-text model, not from the source email:

- `This image is not a chart.`
- `This image is an email excerpt.`
- `Key Information:`
- field-only metadata bullets;
- contact-card summaries;
- mixed analytical bullets such as `Message`, `Content`, `Topics Discussed`, or `Context`.

Some generated summaries are safe to strip when the visible PDF contains the real email body elsewhere. Some are unsafe because the generated `Message:` bullet may be the only parquet text preserving a visible body line, such as the source-checked `EFTA01345530` case.

Implication: smart re-OCR should not summarize. It should produce structured transcription, message segments, and metadata. The evaluation harness should reject generated summary prose in canonical body text.

### 4. Split detection is not the same as split repair

The current nested-message audit can identify candidate boundaries, but many cases still need a segmentation model with provenance:

- A compact `From/Sent/To/Subject` block can be a real missing split, ordinary forwarded context, quoted history, or a source header.
- A redacted `On ... wrote:` line can indicate a real embedded message, but the sender may be unknown.
- A single long OCR line can contain a real boundary but not enough line offset structure for automatic repair.

Implication: reporting should distinguish "audit can flag this" from "pipeline can safely emit canonical message segments." Smart re-OCR should output message segments with page references and confidence, not just cleaned text.

### 5. Footer/signature cleanup improves quality but can expose clustering gaps

Removing repeated DB/JPM/TD visual cards and legal footers reduced noisy body-overlap glue. That is good, but it also revealed places where real same-thread links had been accidentally supported by footer text.

Examples from the 20k bounded builds:

- Signature/footer cleanup reduced related evidence and changed memberships in DB components.
- A scoped wire/WT subject recovery rule was needed because real wire threads should link by subject/participants/time, not by shared DB signature cards.

Implication: a better canonicalization model needs first-class thread evidence: normalized subject continuity, participants, dates, message IDs, quoted-tail overlap, and explicit boundaries. Body overlap alone is not enough.

### 6. Provenance artifacts must be preserved, but not in canonical body text

Source markers such as `EFTA...`, `DB-SDNY`, `SDNY_GM`, and confidentiality/release stamps are often real document provenance, not email body text. Browser review showed many source-stamp examples should not be split.

Implication: extraction should produce sidecars for source artifacts. Canonical body text should exclude those artifacts, but audit/debug views should retain them.

## Current Evidence Baseline

Useful checkpoint numbers:

- Reviewed audit baseline neighborhood: 425 rows / 30 docs with candidates.
- Current reviewed audit after EML marker-only quoted-history scoring: 394 rows / 41 docs scanned, 59 possible missing-split rows.
- Prior sample baseline: 2,035 medium/high rows and 1,778 possible missing-split rows.
- Current prior-sample row-doc rerun: 1,861 medium/high rows and 1,636 possible missing-split rows.
- Latest clustering-affecting 20k build after generated signature-summary cleanup: 4,235 linked rows, 19,359 clusters, largest cluster 63, related evidence 8,292.
- Current DOJ re-OCR ranker from split-audit, residual-artifact, and linked-cluster-delta inputs: 98,300 candidate docs; top 20,000 written to scratch; 10 cluster-delta docs now surface in the capped queue; 149 docs currently have known raw PDF URLs.

These numbers should not be interpreted as "done." They show that targeted cleanup reduces noise and clarifies remaining hard cases.

## Recommended Handoff Narrative

For a manager:

> We spent the first phase using deterministic heuristics to characterize the data-quality problem and build evaluation gates. The result is not merely a larger ruleset; it is a taxonomy of extraction failures and a source-backed test harness. The next high-leverage step is selective smart re-OCR for DOJ PDFs, because many remaining failures are layout and segmentation problems created by weak OCR. We should keep raw EML sources on a separate parser path.

For a new agent:

> Do not continue blindly adding body regexes. Use the current heuristics and audits to select DOJ PDFs for structured re-OCR, then validate the outputs against reviewed examples, prior-sample audits, and bounded clustering deltas. Keep source PDF visual checks and local EML checks separate.

## Operational Handoff

Use `issues/strategy/reocr_strategy_handoff_2026_05_29.md` for the current Re-OCR strategy, source-check rules, output schema, ranker command, evaluation gates, and next pilot package.

Use the surrounding issue files for specific queues and labels:

- `issues/strategy/smart_reocr_pilot_candidates_2026_05_29.md`: concrete DOJ PDF candidates, controls, and explicit EML out-of-scope rows.
- `review/manifests/reocr_pilot_candidates.jsonl`: canonical source-backed starter manifest for the DOJ PDF pilot.
- `issues/strategy/smart_reocr_corpus_wide_ranking_gap_2026_05_29.md`: ranker scale evidence and mirror-lookup gaps.
- `issues/unsplit_or_improperly_split_documents.md`: source-marker leakage vs true embedded-message splitting.
- `issues/strategy/unsplit_review_feedback_2026_05_01.md`: browser-reviewed labels and examples.
- `issues/eml_parser_issues.md`: why Yahoo/Ehud rows are EML parser/body-stripping work, not PDF OCR work.
- `issues/mixed_thread_ddos_docs.md`: mixed-provenance edge cases to ignore for general heuristics.
