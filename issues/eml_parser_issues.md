# EML parser and grouped-thread body issues

Status: open.

Some unsplit-looking examples are not simply missing body-boundary splits. They appear to involve EML-specific parsing or Jmail backend grouping behavior, especially when several `.eml` source files are grouped into one browser thread and each message still carries duplicated quoted/replied body text.

## Concrete examples

| Jmail URL | Source / context | Observed issue | Desired behavior |
|---|---|---|---|
| https://jmail.world/thread/2feb87a40bc457a47cb6148a86681589?view=inbox | DDOS pure EML Yahoo dataset | The web UI appears split into three messages, but each rendered message still contains replied/nested body content. Unclear whether this is native EML body text, parser body-stripping failure, or database grouping/merge behavior. | Keep the top-level EML message raw, but produce a clean current-body view that strips duplicated replied history. Preserve nested/replied fragments separately for audit. |
| https://jmail.world/thread/b5aa5253d2b9303391d8cdeece92a20b?view=inbox | Drop Site synthetic EML dataset from Ehud Barak inbox; subject family includes `Reporty advances report re New Investment` | Message grouping may be correct by subject/date, but many messages retain nested/replied body content after splitting. The UI/raw-EML download path appears to expose only one message from a multi-EML bundle. | Maintain per-source-EML identity and raw download targets for every grouped message. Strip quoted/replied history from each canonical current-body view. |
| https://jmail.world/thread/fcbf13d17f8f2aff28298b701ce617b0?view=inbox | Same EML/body-stripping family as above | Appears split correctly in the web UI, but nested/replied body content is duplicated across every message instance. | Audit grouped EML messages for repeated suffix/history payloads and avoid treating duplicated quote history as current-message text. |
| https://jmail.world/thread/86dbec7611236444db96f013ab3fa366?view=inbox | Mobile-signature review example | UI grouping may be by same subject, but downloading raw EML appears to expose only one EML rather than every grouped source message. | Expose per-message/per-EML raw artifacts and keep grouped-thread display separate from raw-source provenance. |

## Attached EML regression notes

Two attached EMLs make the distinction concrete:

- `Re_ responsibilities. - Jay Lefkowitz _JLefkowitz@kirkland.com_ - 2008-06-01 1714.eml` is a single `text/plain` EML with a top-level reply and a literal `----- Original Message -----` block in the body. The nested message is body text, not a MIME child part.
- `Re_ Need Assistance Detecting Unauthorized access of my accounts (KMM109077396V60681L0KM) - jeffrey epstein _littlestjeff@yahoo.com_ - 2007-11-15 2218.eml` is a single `text/plain` Yahoo EML whose body contains a top-level reply, an `Original Message` block, and a `Forwarded Message` block. Again, the message chain is body text, not a multipart EML hierarchy.

These cases should not be fixed by pretending every body delimiter is an EML attachment or MIME part. The safer model is:

```text
one raw EML source
  -> one raw top-level message record
  -> cleaned current-body view
  -> zero or more quoted/nested body fragments with boundary evidence
  -> provenance linking the fragments back to the raw EML
```

## Failure modes to guard against

1. **Grouped EML thread hides raw-source multiplicity.** A browser thread may contain multiple source EMLs, but the raw-EML download route may expose only one of them.
2. **Correct grouping with dirty current bodies.** Messages may be grouped and split correctly, while their canonical bodies still include nested/replied history.
3. **Boundary evidence confused with MIME structure.** `Original Message`, `Forwarded Message`, and `On ... wrote:` boundaries inside `text/plain` are body-level boundaries, not child MIME parts.
4. **Repeated nested history becomes clustering glue.** If every grouped message retains the same quoted suffix, body hashes and linked-cluster matching can overstate similarity.

## Implementation tasks

- Add EML ingest metadata fields for source filename, source EML identity, top-level `Message-ID`, and raw artifact route.
- Preserve raw EML body exactly, but run body-boundary detection to produce cleaned current-body and nested-fragment views.
- When grouping multiple EMLs into one Jmail thread, expose a raw artifact/download target per grouped message, not just one target for the thread.
- Add an audit that detects repeated quoted/nested suffixes across messages in the same grouped EML thread.
- Keep EML grouping/parsing issues separate from the source-marker cleanup path and from true source-document unsplit repairs.
