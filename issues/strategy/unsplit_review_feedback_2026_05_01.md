# Unsplit review feedback triage — 2026-05-01

This file records concrete browser-reviewed labels for examples from the unsplit/body-repair audit. It should guide detector scoring and avoid treating source/exporter stamps as split boundaries.

Machine-readable durable labels from the companion CSV now live in
`../review/labels/split_boundary.jsonl`. Keep this Markdown as the
human-readable review rationale and historical triage reference.

## Key takeaways

- Multiple `DB-SDNY`, `SDNY_GM`, and `EFTA` values usually mean the same document passed through different agencies/exporters; they are provenance artifacts, not split boundaries.

- The most actionable new detector gap is the redacted-sender `On <date> ... wrote:` pattern, including cases where `wrote:` is forced onto the next line.

- Compact forwarded header blocks are not automatically split failures; several are just normal third-party forwarded context.

- EML cases need a separate parser/grouping/body-stripping issue because the thread can be grouped correctly while each emitted message still contains duplicated quoted history.

## Status counts

| Status | Count |
|---|---:|
| `correct_no_missing_split` | 6 |
| `correctly_split_already` | 4 |
| `do_not_split` | 2 |
| `eml_parser_issue` | 1 |
| `eml_parser_issue_ok_split` | 1 |
| `eml_parser_issue_unsure` | 3 |
| `incorrectly_unsplit` | 17 |
| `incorrectly_unsplit_duplicate_note` | 1 |
| `incorrectly_unsplit_probable` | 2 |
| `likely_do_not_split` | 4 |
| `partially_split_missing_boundary` | 2 |

## Labeled examples

| Bucket | Status | Link | Note |
|---|---|---|---|
| source/exporter stamps | `do_not_split` | https://jmail.world/thread/EFTA01366063?view=inbox | Single message; attachments/confidential indicators and DB-SDNY/SDNY_GM/EFTA IDs are provenance/exporter artifacts. |
| source/exporter stamps | `do_not_split` | https://jmail.world/thread/EFTA01791963?view=inbox | Single message; tracking/marker-like content should not be split. |
| source-marker leakage | `likely_do_not_split` | https://jmail.world/thread/EFTA01263288?view=inbox | Most source-marker leakage examples are single-message threads; treat stamps as provenance cleanup. |
| source-marker leakage | `likely_do_not_split` | https://jmail.world/thread/EFTA01263290?view=inbox | Most source-marker leakage examples are single-message threads; treat stamps as provenance cleanup. |
| source-marker leakage | `likely_do_not_split` | https://jmail.world/thread/EFTA01265223?view=inbox | Most source-marker leakage examples are single-message threads; treat stamps as provenance cleanup. |
| source-marker leakage | `correctly_split_already` | https://jmail.world/thread/EFTA01265313?view=inbox | One of the source-marker examples that should be split but appears already split correctly. |
| source-marker leakage | `likely_do_not_split` | https://jmail.world/thread/EFTA01266757?view=inbox | Most source-marker leakage examples are single-message threads; treat stamps as provenance cleanup. |
| source-marker leakage | `correctly_split_already` | https://jmail.world/thread/EFTA01267629?view=inbox | One of the source-marker examples that should be split but appears already split correctly. |
| source marker + embedded evidence | `correctly_split_already` | https://jmail.world/thread/EFTA01268334?view=inbox | Already split correctly. |
| source marker + embedded evidence | `correctly_split_already` | https://jmail.world/thread/EFTA01268339?view=inbox | Already split correctly. |
| source marker + embedded evidence | `incorrectly_unsplit` | https://jmail.world/thread/EFTA01268343?view=inbox | Rafael Otoya email should be separate. |
| source marker + embedded evidence | `incorrectly_unsplit` | https://jmail.world/thread/EFTA01268345?view=inbox | Redacted sender boundary: parser likely missed `On Nov 13, 2018, at 3:42 PM. / wrote:`. |
| source marker + embedded evidence | `partially_split_missing_boundary` | https://jmail.world/thread/EFTA01268347?view=inbox | Thread is split in two but missed redacted-sender email: `On Jan 15. 2019. at 4:54 PM. wrote:`. |
| source marker + embedded evidence | `partially_split_missing_boundary` | https://jmail.world/thread/EFTA01268375?view=inbox | Appears partly correct but should be 3 messages: Rafael Otoya, Richard Kahn, and a redacted September 28 sender. |
| source marker + embedded evidence | `incorrectly_unsplit` | https://jmail.world/thread/EFTA01268391?view=inbox | Redacted sender issue. |
| source marker + embedded evidence | `incorrectly_unsplit` | https://jmail.world/thread/EFTA01268396?view=inbox | Should be two messages. |
| source marker + embedded evidence | `incorrectly_unsplit` | https://jmail.world/thread/EFTA01268397?view=inbox | Should be two messages. |
| explicit original/forwarded | `incorrectly_unsplit` | https://jmail.world/thread/cffd46d5af8f9bc29fb07179ab1ca5c3?view=inbox | Should be two messages. |
| explicit original/forwarded | `incorrectly_unsplit` | https://jmail.world/thread/3b4a4b7496d2663b210643c8fc62ec4e?view=inbox | Should be two messages. |
| explicit original/forwarded | `eml_parser_issue_unsure` | https://jmail.world/thread/2feb87a40bc457a47cb6148a86681589?view=inbox | UI appears split into 3 messages, but each message carries nested/replied body content; DDOS pure EML Yahoo dataset. |
| explicit original/forwarded | `incorrectly_unsplit` | https://jmail.world/thread/13f24c1e9c39611bc254877c1d4e2105?view=inbox | Incorrectly unsplit. |
| explicit original/forwarded | `eml_parser_issue_unsure` | https://jmail.world/thread/b5aa5253d2b9303391d8cdeece92a20b?view=inbox | Splits might be correct, but nested/replied body content was not stripped; Drop Site synthetic EML dataset. |
| explicit original/forwarded | `incorrectly_unsplit` | https://jmail.world/thread/67fee307cac3abc34404c06669575e40?view=inbox | Should be two messages. |
| compact header blocks | `correct_no_missing_split` | https://jmail.world/thread/b260d23c23ce7c703c0a2196b7db9190?view=inbox | Normal forwarded context from a third party; no missing split. |
| compact header blocks | `correct_no_missing_split` | https://jmail.world/thread/92d443c2f40ac6c9ae7e2e24f0f0a8b4?view=inbox | Normal forwarded context from a third party; no missing split. |
| compact header blocks | `correct_no_missing_split` | https://jmail.world/thread/8657ef2f7f8233763e018f8285b55779?view=inbox | Normal forwarded context from a third party; no missing split. |
| compact header blocks | `correct_no_missing_split` | https://jmail.world/thread/2ea2dafce3d969549d842a8de376a3c1?view=inbox | Normal forwarded context from a third party; no missing split. |
| compact header blocks | `correct_no_missing_split` | https://jmail.world/thread/9603d6dafe22fbdcc95dc381ab830602?view=inbox | Normal forwarded context from a third party; no missing split. |
| multiple header blocks | `incorrectly_unsplit` | https://jmail.world/thread/4ffa7345d5366f9f6818cd2a4ef9ddb9?view=inbox | Incorrectly unsplit. |
| multiple header blocks | `correct_no_missing_split` | https://jmail.world/thread/17bba1c105ed28c0840f11985689acd9?view=inbox | Normal forwarding; correct. |
| multiple header blocks | `incorrectly_unsplit_probable` | https://jmail.world/thread/e92b97058e3f01af610286ea0207b79d?view=inbox | Lesley sent a longer conversation; that message should be from Lesley, then Jeff response should be split. |
| multiple header blocks | `incorrectly_unsplit` | https://jmail.world/thread/03f5d3769bfed8e480fa08cd89abfcf4?view=inbox | Incorrectly unsplit. |
| gmail/apple on-wrote | `eml_parser_issue` | https://jmail.world/thread/b5aa5253d2b9303391d8cdeece92a20b?view=inbox | `Reporty advances report re New Investment` family: grouped EMLs, sloppy duplicated nested content, raw EML route exposes only one message. |
| gmail/apple on-wrote | `incorrectly_unsplit` | https://jmail.world/thread/418bf00e1d6d4ef5831f1e8eefa2572d?view=inbox | These should all be split. |
| gmail/apple on-wrote | `eml_parser_issue_unsure` | https://jmail.world/thread/fcbf13d17f8f2aff28298b701ce617b0?view=inbox | Appears split correctly, but nested/replied body content is duplicated across every split message. |
| gmail/apple on-wrote | `incorrectly_unsplit` | https://jmail.world/thread/2cbc90be60b33f8dd18bcf97f2ff497c?view=inbox | Should be split into 3: from Ben, reply, from Ben again. |
| raw rfc/mime fragments | `incorrectly_unsplit` | https://jmail.world/thread/32d6ca6d1ec9f424c352e76492374b91?view=inbox | MIME content is present, but main message from dkiesq should be split from Jeff reply. |
| raw rfc/mime fragments | `incorrectly_unsplit` | https://jmail.world/thread/5b5f84152920c1f100e8af5af71681bf?view=inbox | Raw RFC/MIME content is irrelevant; should be email and reply between Jeff and Ehud. |
| raw rfc/mime fragments | `incorrectly_unsplit` | https://jmail.world/thread/0189828f88d6a7ed049159342f88730f?view=inbox | Legit forwarded email from Larry to dkiesq sent to Jeff, then Jeff replies. |
| raw rfc/mime fragments | `incorrectly_unsplit_duplicate_note` | https://jmail.world/thread/0189828f88d6a7ed049159342f88730f?view=inbox | Duplicate URL in feedback: Sarah Kellen forwarded a message from ballerina Simona to Jeff, then Jeff replies. Verify whether this should map to another raw-RFC example. |
| mobile signature | `eml_parser_issue_ok_split` | https://jmail.world/thread/86dbec7611236444db96f013ab3fa366?view=inbox | Probably OK in UI, but grouped/raw EML download only shows one EML; document in EML parser issues. |
| mobile signature | `incorrectly_unsplit` | https://jmail.world/thread/EFTA01775836?view=inbox | Back-and-forth between Epstein and Brunel; PDF parser errors and stray equals signs likely hurt interpretation. |
| mobile signature | `incorrectly_unsplit_probable` | https://jmail.world/thread/EFTA01786636?view=inbox | Partially split, but parser struggled because of redacted content. |
