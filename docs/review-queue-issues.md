# Review Queue UI Issues

## Overview

The current review queue is difficult to use because several UI labels, decision options, links, and evidence blocks are ambiguous or duplicated. The main problems are:

- The split/cluster headers do not clearly describe what the reviewer is looking at.
- Document-level links are either duplicated or placed outside the document cells where they are needed.
- Technical metadata is visually prominent even when it is not useful for review.
- Decision options mix mutually exclusive review outcomes with a non-exclusive re-OCR recommendation.
- Some terms, especially “mixed cluster” and “subcluster,” are unclear without a glossary.
- Evidence is often shown as raw JSON, which is not reviewable without additional interpretation.
- Notes are split across multiple fields when a single reviewer note would usually be clearer.

## Recommended UI Changes

### 1. Rename ambiguous headers

Current header:

```text
Current Split
```

Problem: this is confusing because the view may show several splits or several document cells, not one singular split.

Recommended label:

```text
Current Document Splits
```

This is slightly more verbose, but it is the least ambiguous option.

Other acceptable variants:

- `Current Splits` — shorter, but still somewhat vague.
- `Current Document Split` — only use this when the view truly shows one document split candidate.
- `Current Duplicate Cluster` — use for duplicate-cluster review items.
- `Current Split Boundary Candidate` — use for split-boundary review items.

### 2. Move document links into the document cell

Problem: raw Jmail links are visible at the top of the page and again inside the split cells. This is confusing, and it forces reviewers to jump between the header and the document content.

Recommended behavior:

- Remove raw document links from the top-level header area.
- Show document links inside each document/split cell.
- Use compact pill-style buttons instead of raw URLs.
- Include both the Jmail link and the native source link when available.

Suggested pills:

```text
[Jmail] [DOJ]
```

or, depending on the source:

```text
[Jmail] [House Oversight]
[Jmail] [Filestein Mirror]
[Jmail] [Source unavailable]
```

Notes:

- If the document is from DOJ, expose the direct DOJ/native source link next to the Jmail link.
- If the document is from House Oversight or another public source, expose that source link when available.
- If the source is unavailable due to DDoS, missing source data, or other access constraints, show a disabled or explanatory pill such as `Source unavailable`.

### 3. Simplify the split/document cell header

Current example:

```text
doj_epstein_files_transparency_act | 1 messages
```

Problem: this takes too much space in a single split cell view. The source name is useful, but it should be presented as document metadata. The message count is useful but should not dominate the header.

Recommended layout:

```text
doj_epstein_files_transparency_act                         ● 1
[Jmail] [DOJ]

From:    ...
Subject: ...
Date:    ...
```

Where:

- `doj_epstein_files_transparency_act` appears as the document/source label inside the cell.
- The message count appears as a small badge in the corner.
- A red circular badge with the message count is preferable to the text `1 messages`.
- `Date` / timestamp should use the same status, font, and visual styling as `From` and `Subject`.

### 4. Hide low-value technical metadata by default

Current visible metadata:

```text
row vol00009-efta00580297-pdf | index 0
```

Problem: this is not useful during normal review and adds noise.

Recommended behavior:

- Hide this metadata by default.
- Expose it only on hover, in a details expander, or in a developer/debug section.
- Label it clearly as technical metadata.

Suggested hover/debug copy:

```text
Technical details: row vol00009-efta00580297-pdf · index 0
```

### 5. Separate decisions from the re-OCR recommendation

Problem: re-OCR appears both as a decision option and as a checkbox. It is not mutually exclusive with the main decision, so it should not be a decision-level option.

Recommended behavior:

- Remove re-OCR from mutually exclusive decision options.
- Keep re-OCR as an independent recommendation checkbox.
- Allow it to be combined with any decision.

Example:

```text
Decision: Wrong split -- but proposed split is wrong too
Checkbox: ☑ Recommend re-OCR
```

### 6. Add a decision glossary or hover definitions

Problem: several decision labels are confusing without definitions.

Recommended behavior:

- Add hover tooltips or a visible glossary for every decision option.
- Use plain-language labels where possible.
- Avoid jargon such as `subcluster` unless it is defined.

## Suggested Decision Taxonomy

### Split-boundary review decisions

Use these for review items such as:

```text
split_boundary:EFTA01298799:EFTA01298799-0:0:0
```

| Decision label | Meaning |
|---|---|
| `No change -- current split is correct` | Reject the candidate split; the current document split should stay as-is. |
| `Wrong split -- proposed split fixes it` | Accept the displayed candidate split boundary. |
| `Wrong split -- but proposed split is wrong too` | The current split is wrong, but the proposed boundary is also not clearly correct or not sufficient. |
| `Uncertain / needs investigation` | The reviewer cannot confidently decide from the current UI and wants the system or LLM to gather more context. |

Remove from this list:

```text
Recommend re-OCR
```

Keep it as an independent recommendation checkbox instead.

### Duplicate-cluster review decisions

Use these for review items such as:

```text
duplicate_cluster:cluster_873121:0372197363c3ca86
```

| Decision label | Meaning |
|---|---|
| `Cluster is correct` | The items belong together as duplicates, near-duplicates, or members of the same email/thread family. |
| `Cluster is incorrect` | The current cluster should not be accepted as one duplicate/thread family. Use the reviewer note to explain whether it has outliers, repeated sends, or another grouping problem. |
| `Uncertain / needs investigation` | The reviewer sees ambiguity and wants the system or LLM to inspect timestamps, source documents, headers, and similarity before deciding. |

Duplicate-cluster cases also include one checkbox:

```text
☐ Documents are identical email sets
```

Check it only when each document contains the same emails. Leave it unchecked
when the cluster is correct but one document has more/fewer emails or a
different subset of the same thread, and explain that distinction in the
reviewer note.

## Evidence Display Improvements

Problem: evidence is currently presented as raw JSON. This is difficult to interpret during review.

Recommended behavior:

- Render evidence as a human-readable explanation first.
- Keep raw JSON behind an expandable `View raw evidence` control.
- Show the specific fields that support the hypothesis.
- Highlight message boundaries, sender/recipient changes, subject changes, timestamp gaps, OCR confidence issues, and source-document differences.

Suggested evidence layout:

```text
Evidence summary
- Sender changes from Bradley to Vijay at the candidate boundary.
- Forward/reply structure suggests multiple nested messages.
- OCR quality may be affecting header extraction.

Key fields
| Field | Before boundary | After boundary |
|---|---|---|
| From | Bradley | Vijay |
| To | Vijay | Alika, Mayur |
| Subject | ... | ... |
| Timestamp | ... | ... |

[View raw evidence]
```

## Notes Field Cleanup

Problem: there are currently two note fields:

```text
Note
Corrective split note
```

This creates uncertainty about where the reviewer should write their actual judgment.

Recommended behavior:

- Use a single reviewer note field.
- Optionally provide a structured helper prompt above the field.
- If a corrective split requires structured data, collect that separately from the prose note.

Recommended field:

```text
Reviewer note
```

Optional helper text:

```text
Describe what appears wrong, what the correct grouping or split should be, and what extra context the system should check.
```

## Suggested Document Cell Layout

```text
┌──────────────────────────────────────────────────────────────┐
│ doj_epstein_files_transparency_act                    ● 3     │
│ [Jmail] [DOJ]                                                │
│                                                              │
│ From:    Richard                                             │
│ Subject: ...                                                 │
│ Date:    ...                                                 │
│                                                              │
│ Message preview / extracted body...                          │
│                                                              │
│ Technical details hidden by default                          │
└──────────────────────────────────────────────────────────────┘
```

For multi-message documents, show each message as a subcell, but keep the document-level links and source pills in the parent document cell.

## Manual Review Seed Cases

### Case 1: Split-boundary review

```text
split_boundary:EFTA01298799:EFTA01298799-0:0:0
```

#### Observed UI issues

- Header says `Current Split`, but the view shows one document with three messages.
- The document cell has three subcells but does not contain the necessary document links.
- Two links appear at the top instead of being shown as `Jmail` and native-source pills inside the document element.
- The hypothesis is vague:

```text
The current parquet document may be missing a message split at this candidate boundary.
```

- The only visible hypothesis option is already selected, and there is no clear way to unselect it or choose a different hypothesis.
- Evidence is shown as a JSON blob and is not human-readable.
- Decision options are unclear for this split-specific case.
- Re-OCR appears both as a decision and as a checkbox.
- There are two note fields: `Note` and `Corrective split note`.

#### Suggested manual review value

```text
Decision: Wrong split -- but proposed split is wrong too
Checkbox: Recommend re-OCR
```

#### Reviewer note

```text
Original message appears to be from Richard to Steward, CC Bradley. That message was forwarded from Bradley to Vijay, and then Vijay replied/forwarded to Alika and Mayur. The current split appears wrong. The UI should show a clearer proposed boundary and human-readable evidence explaining which headers, timestamps, and message bodies support the split.
```

#### Follow-up needed

- Show the Jmail and native DOJ/source links inside the document cell.
- Convert the raw evidence JSON into a readable boundary explanation.
- Make it clear which boundary is proposed.
- Allow `Recommend re-OCR` as a recommendation checkbox, not as the primary decision.
- Replace the two note fields with one `Reviewer note` field.

### Case 2: Duplicate-cluster review

```text
duplicate_cluster:cluster_873121:0372197363c3ca86
```

#### Observed UI issues

- The reviewer has to click each Jmail link, then click each `DOJ original` link inside Jmail to see the native document.
- This doubles the number of required clicks and makes cluster review too slow.
- Native source links should be exposed directly in each document cell as pills.
- The current decision labels do not provide a good way to mark this as uncertain while giving the LLM a useful hint.

#### Suggested manual review value

```text
Decision: Uncertain / needs investigation
Checkboxes: None unless OCR/source quality problems are visible
```

#### Reviewer note

```text
Automated EarthLink email cluster. The items look like duplicates or near-duplicates, but they may represent separate automated sends roughly 10 minutes apart. Some appear to have the same or very similar timestamps. Compare native DOJ/source documents, message headers, timestamps, and body similarity before deciding whether this should remain one duplicate cluster, be split by send instance, or be marked as true duplicates.
```

#### Follow-up needed

- Add direct native-source pills next to each Jmail pill.
- Add an `Uncertain / needs investigation` decision.
- Let reviewer notes act as hints for the LLM or downstream review pass.
- Show timestamps in a normalized, comparable way across all cells in the cluster.

## Acceptance Criteria

- The header accurately reflects the review type: split-boundary, document split, or duplicate cluster.
- Raw document links are not shown in the top-level header when they belong to individual documents.
- Every document cell includes compact link pills for Jmail and native source when available.
- Message counts are shown as compact badges, not as large text in the title line.
- Technical row/index metadata is hidden by default and available only on hover or in a debug/details section.
- Timestamps use the same visual hierarchy as `From` and `Subject`.
- `Recommend re-OCR` exists only as a checkbox, not as a mutually exclusive decision.
- Every decision option has a hover definition or glossary entry.
- Ambiguous duplicate-cluster labels are collapsed into `Cluster is incorrect`; reviewers can explain the exact grouping problem in the note.
- Split-boundary and duplicate-cluster cases use different decision sets where appropriate.
- Evidence is shown as a readable summary/table, with raw JSON hidden behind an expander.
- The UI has one main `Reviewer note` field per review item.
- Reviewers can select `Uncertain / needs investigation` and leave a hint for a later LLM or manual pass.
