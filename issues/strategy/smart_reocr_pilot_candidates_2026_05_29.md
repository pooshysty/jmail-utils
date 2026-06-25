# Smart Re-OCR Pilot Candidates

Status: open / handoff queue.

Companion docs:

- `issues/strategy/reocr_strategy_handoff_2026_05_29.md`
- `issues/strategy/canonicalization_strategy_intuitions_2026_05_29.md`
- `review/manifests/reocr_pilot_candidates.jsonl`
- `issues/strategy/smart_reocr_corpus_wide_ranking_gap_2026_05_29.md`

This is a starting queue for a selective DOJ/EFTA PDF re-OCR pilot. It is not a final ranked corpus-wide queue. It collects source-backed examples that already taught us something about canonicalization failure modes, so a new agent can start with concrete documents rather than rediscovering the same cases.

Important: `Tier 1` and `Tier 2` here mean pilot-review tiers, not corpus-wide priority classes. A full corpus-wide queue should likely contain thousands or more documents after ranking. See `issues/strategy/smart_reocr_corpus_wide_ranking_gap_2026_05_29.md`.

Do not put Yahoo or Ehud Barak raw EML rows in this queue. Those belong in an EML parser/body-stripping queue.

## Pilot Selection Principles

A good first pilot should include:

- true split-boundary failures;
- generated OCR-summary contamination;
- attachment/header metadata contamination;
- visual signature and legal-footer contamination;
- clustering cases where cleanup changed membership or exposed missing thread evidence;
- at least a few negative/control cases where a reviewed note or detector signal should not cause an over-aggressive rewrite.

The pilot should be small enough for visual review. Start with 25 to 50 PDFs, not the whole corpus.

## Current Tier 1 Heuristic Baseline

Current baseline artifacts for the 25 Tier 1 docs:

- `.workspace/out/reocr_pilot_tier1_current_nested.csv`
- `.workspace/out/reocr_pilot_tier1_current_nested.jsonl`
- `.workspace/out/reocr_pilot_tier1_current_nested.md`

Baseline metrics from the existing split-audit heuristics:

- 25 Tier 1 docs scanned.
- 20 medium/high candidate rows across 11 docs.
- 14 docs emit no current medium/high split-audit rows.
- All 20 emitted rows are `possible_missing_split=True`.
- Severity split: 14 medium, 6 high.
- Most visible docs: `EFTA01786636` (6 rows), `EFTA01345535` (3 rows), `EFTA01268347` (2 rows), and `EFTA01279948` (2 rows).

The no-row Tier 1 docs still belong in the pilot because they exercise generated-summary, attachment/header, visual-signature, footer, and clustering failure modes that are not fully represented by split-audit row counts.

## Tier 1: First 25 Recommended PDFs

These are the strongest initial candidates because they are source-backed, have known public PDF mirror IDs in notes, and cover the main failure modes.

| Doc ID | PDF | Failure mode | Why it belongs in the pilot | Expected smart re-OCR value |
|---|---|---|---|---|
| `EFTA01268347` | `https://filestein.com/pdf/3405` | Redacted `On ... wrote:` boundary | Raw PDF page 2 shows a real Jan 15, 2019 redacted-sender boundary that parquet split across lines. | Test whether model segments a redacted reply boundary without inventing sender identity. |
| `EFTA01786636` | `https://filestein.com/pdf/208093` | Multiple damaged redacted reply boundaries | Raw PDF pages 1-2 show several real `On <date> ... wrote:` boundaries rendered as redacted/mailto tails and damaged `wro e:` OCR. | Test multi-message segmentation and redaction handling. |
| `EFTA01268391` | `https://filestein.com/pdf/3424` | Visual signature card mixed into body | PDF shows Rafael Otoya's body, a TD/Ameritrade visual card, then Richard Kahn's prior message. | Test body/signature-card separation and quoted message segmentation. |
| `EFTA01268396` | `https://filestein.com/pdf/3428` | Short current reply plus prior message | PDF shows top `Any answer?`, signature/footer material, then prior Apple gift-card message. | Test preserving tiny current bodies while separating prior message and footer. |
| `EFTA01268397` | `https://filestein.com/pdf/3429` | Portrait/signature page after real message | Page 1 has the real embedded Rafael message; page 2 is only portrait/signature material. | Test page-level classification of body vs visual signature artifact. |
| `EFTA00067504` | `https://filestein.com/pdf/850699` | Generated `Key Information` / contact-summary residue | PDF shows a real DOJ email chain and AUSA phone/fax signature; parquet had generated bullets and image-summary prose. | Test rejection of generated summary prose and preservation of real chain. |
| `EFTA00040778` | `https://filestein.com/pdf/849894` | Generated email-header scaffold | PDF shows real top note and nested interview-call thread; parquet inserted generated header summary scaffold. | Test strict extraction of visible headers/body without model-generated wrapper text. |
| `EFTA00067525` | `https://filestein.com/pdf/850711` | Metadata-only generated email excerpt | PDF shows ordinary headers, real question, AUSA signature rows, and older quoted messages. | Test metadata block separation and message-chain segmentation. |
| `EFTA00066935` | `https://filestein.com/pdf/850562` | Several generated `Key Information` blocks | PDF shows real `Epstein SW returns` chain without generated metadata bullets. | Test multi-message chain extraction when generated summaries were interleaved. |
| `EFTA00076621` | `https://filestein.com/pdf/851783` | Generated thread metadata around real press/arrest chain | PDF shows Daily Beast link and real replies; parquet added header bullets. | Test preserving links/body while removing generated metadata. |
| `EFTA00065510` | `https://filestein.com/pdf/850406` | Generated email-excerpt metadata before real body | PDF shows Maxwell conferral/discovery thread with visible redacted body text and `Thanks`. | Test preserving redacted visible body while excluding generated scaffold. |
| `EFTA01345530` | `https://filestein.com/pdf/17541` | Unsafe generated `Message:` summary case | Notes say generated `Message: Great. Thanks!` bullet is the only parquet text carrying the visible body line. | Critical safety test: re-OCR should recover visible body directly instead of relying on generated summary. |
| `EFTA00077349` | `https://filestein.com/pdf/851881` | Attachment/header metadata plus generated signature summary | PDF shows top `Attachments` / `Inline-Images`, real OVS application note, and Edwards Pottinger visual signature card. | Test header artifact, real body, and visual signature-card separation. |
| `EFTA00071553` | `https://filestein.com/pdf/851041` | Categorized attachment list before body | PDF shows long top attachment list and real explanatory sentence beginning below. | Test attachment-list metadata vs body prose about attachments. |
| `EFTA00080963` | `https://filestein.com/pdf/852511` | MIME placeholders after real messages | PDF shows real voicemail-related messages followed by repeated `<mime-attachment>` placeholders across pages. | Test attachment placeholders as metadata, not body text. |
| `EFTA01345149` | `https://filestein.com/pdf/17160` | `.msg` attachment metadata before high-risk account body | PDF shows `.msg` attachment list above `Importance: High`, then real remediation message. | Test top header metadata extraction and body start detection. |
| `EFTA01268460` | `https://filestein.com/pdf/3462` | Wrapped attachment filenames and signature-only wrapper | PDF shows attachment filenames in top header, then only Richard Kahn signature before forwarded message. | Test attachment continuations plus signature-only wrapper classification. |
| `EFTA01268447` | `https://filestein.com/pdf/3457` | Signature-only wrapper before forwarded message | PDF shows no prose before `Begin forwarded message:`, only Richard Kahn's signature/contact block. | Test empty-current wrapper detection without erasing forwarded content. |
| `EFTA01279948` | `https://filestein.com/pdf/3807` | Mortgage signature/application block | PDF shows `Thanks Ed.` followed by lender signature/application block, then original messages. | Test preserving short reply and excluding long signature/application card. |
| `EFTA01345535` | `https://filestein.com/pdf/17546` | Deutsche Bank visual signature card | PDF shows current reply/sign-off ending `Best, Amanda Kirby`, then a separate DB card before Bella's message. | Test sign-off vs separate visual-card boundary. |
| `EFTA01358124` | `https://filestein.com/pdf/28314` | DB signature-card overlap changed clustering | PDF shows short substantive same-subject messages separated by DB cards. | Test extracting real message text so clusters do not depend on card overlap. |
| `EFTA01376741` | `https://filestein.com/pdf/46931` | DB visual card in wire/callback thread | PDF shows `Thanks yes`, quoted incoming-wires text, JJ card, then prior message. | Test message segmentation and footer/card exclusion in thread evidence. |
| `EFTA01345667` | `https://filestein.com/pdf/17678` | Wire-thread recovery after card cleanup | PDF shows `Enhanced Ed wire [C]` reply chain with fed-reference processing. | Test whether structured extraction exposes subject/participant/time thread evidence. |
| `EFTA01361803` | `https://filestein.com/pdf/31993` | Wire/WT thread recovery | PDF shows `JEE Euro acc WT [I]` thread with delivery-notification/wire-reference text. | Test thread continuity without relying on footer overlap. |
| `EFTA01359984` | `https://filestein.com/pdf/30174` | Generated metadata removal changed linked cluster | PDF shows OD Referral reply and embedded transaction-hit reply; metadata removal exposed real overlap. | Test duplicate/forward relationship extraction from visible messages. |

## Tier 2: Expand After First Pilot

These are also source-backed and useful, but can wait until the first 25 establish the workflow.

| Doc ID | PDF | Failure mode | Why to include later |
|---|---|---|---|
| `EFTA01268375` | `https://filestein.com/pdf/3418` | Negative/control: reviewed note may be stale | Raw PDF inspection found no visible September 28 boundary despite the review note. Use to test that re-OCR does not invent missing messages. |
| `EFTA01268345` | Mirror lookup needed | Redacted sender boundary | Existing audit catches `On Nov 13, 2018 ... wrote:` from parquet; use raw PDF once mirror is found. |
| `EFTA01775836` | Mirror lookup needed | Mobile/signature and OCR-damaged reply markers | Raw body has `wro=e:` and `wrot=:` variants; use PDF re-OCR if a mirror is found. |
| `EFTA01268343` | Mirror lookup needed | Reviewed incorrectly unsplit Rafael Otoya email | Include after resolving raw PDF source; reviewed feedback says Rafael Otoya email should be separate. |
| `EFTA01356911` | `https://filestein.com/pdf/27101` | OTC Derivative duplicate/forward relationship | Source check showed substantive OTC Derivative message; useful linked-cluster delta example. |
| `EFTA01356943` | `https://filestein.com/pdf/27133` | OTC Derivative FYI/forward wrapper | Source check showed FYI/forward wrapper around same Ian Salters message/table. |
| `EFTA01376745` | `https://filestein.com/pdf/46935` | Incoming wires thread | Source check showed close `incoming wires [I]` messages separated by DB signatures. |
| `EFTA01345722` | `https://filestein.com/pdf/17733` | Exact generated descriptor line | Used for descriptor-line cleanup; good regression for standalone generated text. |
| `EFTA01364366` | `https://filestein.com/pdf/34556` | Exact generated descriptor line | Used for descriptor-line cleanup; good generated-descriptor regression. |
| `EFTA01298799` | `https://filestein.com/pdf/6987` | Field-only `This is an email.` descriptor | Re-OCR should preserve Richard Kahn signing-authority body without generated header metadata. |
| `EFTA01298802` | `https://filestein.com/pdf/6989` | Field-only image-email descriptor | Re-OCR should preserve Hyperion KYC body without generated descriptor fields. |
| `EFTA01345706` | `https://filestein.com/pdf/17717` | Standalone generated email-header descriptor | Good generated-descriptor negative/provenance test. |
| `EFTA01356495` | `https://filestein.com/pdf/26685` | Standalone generated snippet/header descriptor | Good generated-descriptor negative/provenance test. |
| `EFTA01355961` | `https://filestein.com/pdf/26151` | Standalone generated redacted-fields descriptor | Tests that redacted-field summaries are not body text. |
| `EFTA01356233` | `https://filestein.com/pdf/26423` | `Cases for this Week` linked delta | Re-OCR should confirm the new list/thread link is real content overlap. |
| `EFTA01355942` | `https://filestein.com/pdf/26132` | `Cases for this Week` linked delta | Pair with `EFTA01356233` and `EFTA01355914`. |
| `EFTA01355914` | `https://filestein.com/pdf/26104` | `Cases for this Week` linked delta | Pair with `EFTA01356233` and `EFTA01355942`. |

## Control / Guardrail Cases

These are useful because a stronger model can also over-segment if prompted poorly.

| Doc ID | Why this is a control | Expected behavior |
|---|---|---|
| `EFTA01268375` | Review note appears stale or cross-document after raw PDF inspection. | Do not invent a September 28 sender boundary if it is not visible. |
| `EFTA01366063` | Browser review says source/exporter stamps are not split boundaries. | Preserve source stamps as provenance metadata, not message segments. |
| `EFTA01791963` | Browser review says tracking/marker-like content should stay a single message. | Do not split on source/release marker artifacts. |
| `EFTA01263288` | Source-marker leakage likely single-message thread. | Source markers should go to artifact sidecar, not body or split segments. |
| `EFTA01263290` | Same source-marker leakage control family. | Same as above. |

## Explicitly Out of Scope for DOJ Re-OCR

Do not include these in a PDF re-OCR pilot even though they appear in split-audit outputs:

| Doc ID | Source | Correct path |
|---|---|---|
| `fcbf13d17f8f2aff28298b701ce617b0` | Yahoo raw EML grouped thread | EML parser/body stripping; local raw files under `data/yahoo/eppyboy/`. |
| `418bf00e1d6d4ef5831f1e8eefa2572d` | Yahoo raw EML | EML parser/body stripping. |
| `b5aa5253d2b9303391d8cdeece92a20b` | Ehud Barak reconstructed EML | EML parser/body stripping; local raw files under `data/jeevacation_ehbarak1_eml/`. |
| `1ca03527dd45cea51fe51a21494220d9` | Yahoo raw EML | Deep quoted Hotmail/Exchange history inside grouped EML; not a PDF OCR problem. |
| Mixed-provenance issue docs | Mixed | Ignore for general heuristics unless separately source-backed. |

## Pilot Success Checks

For every pilot batch:

- Keep original parquet OCR and model output side by side.
- Keep source PDF URL and rendered page images available for spot checks.
- Require page/region references for every extracted message segment.
- Compare old vs new body views: lead tokens, quoted tokens, quoted-to-lead ratio, and generated-summary residue.
- Rerun reviewed-doc audit and prior-sample row-doc audit.
- Rerun bounded 20k linked-cluster build only when canonical/clustering body inputs change.
- Inspect meaningful cluster merges/splits by source image before accepting them.
- Reject output that invents redacted names, turns signature cards into body text, or drops provenance artifacts without sidecar records.

## First New-Agent Task

Before making any model calls, review the canonical JSONL candidate manifest in `review/manifests/reocr_pilot_candidates.jsonl` and refresh it from this Markdown queue only if the queue has changed. It uses:

- `doc_id`;
- `source_pdf_url`;
- `tier`;
- `failure_mode`;
- `expected_extraction_behavior`;
- `validation_notes`;
- `source_note_file`;
- `requires_mirror_lookup` boolean.

Then run the first pilot on Tier 1 only.
