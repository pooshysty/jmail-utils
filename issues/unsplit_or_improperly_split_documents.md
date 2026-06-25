# Unsplit or improperly split documents before canonicalization

Status: open / source-artifact detection is implemented for normalization, but corpus-wide sidecars and split repair remain diagnostic.

Some corpus bodies contain material that should be repaired before body canonicalization, hashing, dedupe, clustering, or search snippets treat it as ordinary message text.

There are two separate problems here, and the repair path should keep them separate.

This issue is intentionally narrower than the durable docs:

- `docs/audits.md` documents the current `nested-messages` and `split-review-queue` commands.
- `docs/source-taxonomy.md` describes source families and damage classes for sampling.
- This file remains open because it records the unresolved repair contract, source-reviewed traps, and acceptance criteria for moving from diagnostics to repaired body views.

When the remaining repair/sidecar work is implemented and covered by tests, migrate any still-useful operating guidance into `docs/audits.md` or `docs/source-taxonomy.md` and delete this issue.

## Current repo state

- `jmail_utils/corpus/source_artifacts.py` detects strict source/index markers and can return raw/cleaned body views with extracted marker records.
- `jmail_utils/normalize/body.py` drops strict source/index markers before body normalization, so these markers do not feed the current normalized body hashes and similarity helpers.
- `tests/test_source_artifacts.py` and `tests/test_normalize.py` pin the strict-marker behavior and the alphanumeric-glued false-positive guard.
- `tests/test_nested_message_audit.py` and `tests/test_normalize_quote_and_footer.py` cover several split-boundary and quoted-body edge cases, including redacted or OCR-damaged `On ... wrote:` markers.
- `jmail_utils/repair/audit/split/` remains diagnostic. It emits likely nested-message/split candidates, but it does not yet produce repaired current-body/nested-fragment sidecars.
- `jmail audit split-review-queue` can turn nested-message audit rows into a bounded yes/no/uncertain review queue. Treat that CSV as a labeling aid; canonical reviewed labels should move to a typed harness/JSONL store when one exists.

## 1. Source-marker leakage

The largest class is source/index marker leakage in `content_markdown`. These are usually not embedded emails. They are release or provenance stamps that leaked into the body text.

Treat these strict patterns as damage signals:

```text
EFTA\d{5,}
EFTA_\d{5,}
EFTA_R1_?\d{3,}
```

Avoid a loose `body contains "EFTA"` detector. The audit found a small number of loose-only false positives such as accidental substrings or tracking URLs.

Related markers near the same tail blocks may include values such as:

```text
SDNY_GM_00000965
EFTA_00115048
EFTA01263288
```

### Why it matters

Source markers can poison:

- body hashes;
- similarity scores;
- dedupe and linked-document clustering;
- canonical matching;
- snippets and search text.

The existing provenance classifier knows that `doc_id` values beginning with `EFTA` come from the DOJ / Epstein Files Transparency Act source, but that is source classification only. It does not remove leaked marker strings from body text.

### Implemented behavior

The current source-artifact path already:

1. detects strict source/index markers in body text;
2. returns cleaned body text plus marker records from `repair_source_artifacts`;
3. removes strict markers before canonical body normalization.

### Remaining behavior

The remaining source-artifact repair work is:

1. emit corpus-wide provenance or sidecar metadata for extracted markers;
2. preserve enough evidence to explain what was removed in rendered/debug views;
3. keep raw source text available for audit/debug workflows.

## 2. Embedded-message chains

The second class is actual split/canonicalization damage: a document body contains one or more embedded messages that should be split, segmented, or separately canonicalized.

High-confidence evidence includes:

- `----- Original Message -----` or forwarded-message markers followed by structured headers;
- compact `From` / `Sent` or `Date` / `To` / `Subject` header blocks;
- raw RFC/MIME header fragments in the body;
- multiple compact header blocks;
- multi-message quote chains with stronger support than a lone `On ... wrote:` marker.

A lone Gmail/Apple `On ... wrote:` marker should usually be treated as quoted history, not as an automatic split boundary, unless there are multiple markers or nearby structured headers.

### Desired behavior

Build on the existing nested-message audit, but keep repair as a separate stage:

1. emit candidate boundaries with confidence and reason codes;
2. auto-handle only high-confidence boundaries;
3. send medium-confidence cases to review;
4. canonicalize current-message body text separately from quoted or nested fragments;
5. do not let source IDs or forwarded history contaminate current-message fingerprints.

## Historical audit scale estimate

These counts came from an earlier broad `content_markdown` audit. They are useful for scale intuition, but they are not automatically refreshed live metrics.

A `content_markdown` audit over the parquet found this approximate scope:

| Bucket | Docs | Rows | Interpretation |
|---|---:|---:|---|
| Any repair candidate | 19,767 | 22,119 | Union of source-marker leakage and nested-message evidence. |
| Strict EFTA/source marker leakage | 14,092 | 15,797 | Body contains strict `EFTA...`, `EFTA_...`, or `EFTA_R1...` artifact. |
| Independent nested-message evidence | 7,738 | 8,359 | Would still look split-damaged even ignoring EFTA markers. |
| Overlap: EFTA + nested evidence | 2,063 | 2,037 | Both problems in the same doc/row. |
| Non-EFTA nested-message candidates only | 5,675 | 6,322 | Cleaner estimate of parser-failed-to-split-message-chain cases. |

Primary-cause counts from the same audit:

| Primary cause | Docs | Share of repair candidates |
|---|---:|---:|
| `EFTA...` leaked document/index marker | 7,158 | 36.2% |
| `EFTA_R1...` leaked document/index marker | 6,934 | 35.1% |
| Outlook/forwarded marker + embedded headers | 4,011 | 20.3% |
| Compact `From/Sent/To/Subject` header block | 770 | 3.9% |
| Forwarded/original marker only | 607 | 3.1% |
| Gmail/Apple quoted chain | 177 | 0.9% |
| Multiple compact header blocks | 93 | 0.5% |
| Raw RFC/MIME header block in body | 17 | 0.1% |

Use about **7,738 docs** as the working estimate for actual embedded emails that should probably be segmented or reviewed. Use about **19,767 docs** as the working estimate for anything that may poison canonicalization unless repaired first.


## Browser review feedback update — 2026-05-01

Detailed labels are captured in `unsplit_review_feedback_2026_05_01.md` and `unsplit_review_feedback_2026_05_01.csv`.

The main correction from browser review is that **source/index marker leakage is usually not an email split signal**. Multiple `DB-SDNY`, `SDNY_GM`, and `EFTA` stamps often mean the same document passed through different agencies or exporters at different times. Examples such as https://jmail.world/thread/EFTA01366063?view=inbox and https://jmail.world/thread/EFTA01791963?view=inbox should stay single messages; their fix is provenance-artifact extraction, not splitting.

The highest-value true split gap is the **redacted sender `On ... wrote:` boundary**. PDF/OCR/redaction output can leave only a date and `wrote:` marker, sometimes split across two lines:

```text
On Nov 13, 2018, at 3:42 PM.
wrote:
```

or damaged punctuation:

```text
On Jan 15. 2019. at 4:54 PM. wrote:
```

Those should be reviewable missing-split candidates even without a visible sender. Concrete affected examples include https://jmail.world/thread/EFTA01268345?view=inbox, https://jmail.world/thread/EFTA01268347?view=inbox, https://jmail.world/thread/EFTA01268391?view=inbox, and https://jmail.world/thread/EFTA01786636?view=inbox.

Several compact header block examples are normal forwarded context and should not be auto-split solely because they contain `From` / `Sent` / `To` / `Subject` blocks. Browser-reviewed no-missing-split examples include https://jmail.world/thread/b260d23c23ce7c703c0a2196b7db9190?view=inbox, https://jmail.world/thread/92d443c2f40ac6c9ae7e2e24f0f0a8b4?view=inbox, https://jmail.world/thread/8657ef2f7f8233763e018f8285b55779?view=inbox, https://jmail.world/thread/2ea2dafce3d969549d842a8de376a3c1?view=inbox, and https://jmail.world/thread/9603d6dafe22fbdcc95dc381ab830602?view=inbox.

The EML cases are now tracked separately in `eml_parser_issues.md` because they may involve correct grouping with dirty body-stripping rather than a missing split boundary.

## Remaining implementation boundary

Keep source-artifact extraction separate from nested-message splitting. A leaked `EFTA...` tail marker is usually a provenance repair, not an email split. The desired data flow is:

```text
raw body
  |
  v
source-artifact extraction
  |
  +--> provenance/sidecar marker records
  |
  v
nested-message boundary detection
  |
  +--> repair candidates / review queue
  |
  v
canonical body views
  |
  +--> current-message body
  +--> quoted/nested fragments
  +--> raw audit body
```

## Success criteria

- Strict source markers are absent from canonical body hashes and similarity inputs. Partially covered by `normalize_body` tests.
- Extracted source markers are preserved in metadata or an audit sidecar. The extractor returns marker records, but corpus-wide sidecar emission is still missing.
- The nested-message audit can distinguish already-split messages, likely split candidates, and quoted context.
- High-confidence embedded-message cases can be segmented without introducing global clustering glue.
- Medium-confidence cases remain reviewable instead of being silently auto-split.
- Search snippets and dumps can choose between raw body, cleaned current body, and nested/quoted fragments explicitly.
