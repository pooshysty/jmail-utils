"""Stdlib HTTP review UI for document review cases."""

from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shutil
import shlex
import subprocess
import tempfile
from typing import Any, Mapping
from urllib.error import HTTPError, URLError
from urllib import request as urlrequest
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from jmail_utils.core.artifacts import string_value
from jmail_utils.review.engine.queue import (
    DEFAULT_REVIEW_DECISIONS_PATH,
    append_review_decision,
    latest_review_decisions_by_case,
    review_decision_record,
    validate_review_case_record,
)


PAGE_SIZE = 100
MAX_TRANSCRIPTION_AUDIO_BYTES = 25 * 1024 * 1024
DEFAULT_STT_MODEL = "gpt-4o-transcribe"
DEFAULT_STT_LANGUAGE = "en"
DEFAULT_STT_PROMPT = (
    "Transcribe short English reviewer note dictation exactly. The speaker is reviewing email documents, "
    "document splits, duplicate clusters, OCR quality, source evidence, and review queue cases. "
    "Common terms include OCR, re-OCR, DOJ, EFTA, House Oversight, Barak, Yahoo, Jmail, cluster, split, "
    "thread, duplicate, source PDF, and reviewer note. Prefer ordinary English words for simple test phrases."
)


def _audio_upload_summary(audio: bytes, *, filename: str, content_type: str) -> str:
    signature = audio[:16].hex() or "empty"
    return f"filename={filename or 'unknown'} content_type={content_type or 'unknown'} bytes={len(audio)} signature={signature}"


def _audio_suffix(filename: str) -> str:
    suffix = Path(filename or "").suffix.lower()
    if suffix and len(suffix) <= 8:
        return suffix
    return ".webm"


def _multipart_boundary(content_type: str) -> str:
    marker = "boundary="
    for item in content_type.split(";"):
        text = item.strip()
        if text.startswith(marker):
            return text[len(marker) :].strip('"')
    return ""


def _extract_audio_upload(body: bytes, content_type: str) -> tuple[bytes, str, str]:
    boundary = _multipart_boundary(content_type)
    if not boundary:
        raise ValueError("multipart boundary missing")
    delimiter = ("--" + boundary).encode("utf-8")
    for part in body.split(delimiter):
        if b'name="audio"' not in part:
            continue
        header_blob, separator, payload = part.partition(b"\r\n\r\n")
        if not separator:
            continue
        headers = header_blob.decode("utf-8", errors="replace")
        filename = "note.webm"
        content_subtype = "audio/webm"
        for header in headers.splitlines():
            lower = header.lower()
            if lower.startswith("content-disposition:") and "filename=" in header:
                filename = header.split("filename=", 1)[1].strip().strip('"')
            if lower.startswith("content-type:"):
                content_subtype = header.split(":", 1)[1].strip()
        if payload.endswith(b"\r\n"):
            payload = payload[:-2]
        return payload, filename, content_subtype
    raise ValueError("audio upload field missing")


def _openai_multipart_body(
    *,
    audio: bytes,
    filename: str,
    content_type: str,
    model: str,
    prompt: str = "",
    language: str = "",
) -> tuple[bytes, str]:
    boundary = f"jmail-{uuid4().hex}"
    chunks = [
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\n{model}\r\n".encode("utf-8"),
        f"--{boundary}\r\nContent-Disposition: form-data; name=\"response_format\"\r\n\r\njson\r\n".encode("utf-8"),
    ]
    if prompt:
        chunks.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"prompt\"\r\n\r\n{prompt}\r\n".encode("utf-8"))
    if language:
        chunks.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"language\"\r\n\r\n{language}\r\n".encode("utf-8"))
    chunks.extend(
        [
            (
                f"--{boundary}\r\n"
                f"Content-Disposition: form-data; name=\"file\"; filename=\"{filename or 'note.webm'}\"\r\n"
                f"Content-Type: {content_type or 'application/octet-stream'}\r\n\r\n"
            ).encode("utf-8"),
            audio,
            f"\r\n--{boundary}--\r\n".encode("utf-8"),
        ]
    )
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def _transcode_audio_for_openai(audio: bytes, *, filename: str, content_type: str) -> tuple[bytes, str, str]:
    if os.environ.get("JMAIL_STT_TRANSCODE", "1").strip().lower() in {"0", "false", "no"}:
        return audio, filename, content_type.split(";", 1)[0].strip() or "application/octet-stream"
    ffmpeg = os.environ.get("FFMPEG") or shutil.which("ffmpeg")
    if not ffmpeg:
        return audio, filename, content_type.split(";", 1)[0].strip() or "application/octet-stream"
    with tempfile.TemporaryDirectory(prefix="jmail-stt-normalize-") as tmpdir:
        input_path = Path(tmpdir) / f"input{_audio_suffix(filename)}"
        output_path = Path(tmpdir) / "note.wav"
        input_path.write_bytes(audio)
        result = subprocess.run(
            [
                ffmpeg,
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(input_path),
                "-ac",
                "1",
                "-ar",
                "16000",
                str(output_path),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=120,
        )
        if result.returncode != 0 or not output_path.exists() or output_path.stat().st_size <= 44:
            detail = result.stderr.strip() or f"ffmpeg exited with {result.returncode}"
            raise RuntimeError(
                "Could not read browser microphone audio before transcription: "
                f"{detail}; captured {_audio_upload_summary(audio, filename=filename, content_type=content_type)}"
            )
        return output_path.read_bytes(), "note.wav", "audio/wav"


def _transcribe_with_openai(audio: bytes, *, filename: str, content_type: str) -> str:
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Set OPENAI_API_KEY or JMAIL_STT_COMMAND to enable transcription")
    model = os.environ.get("JMAIL_STT_MODEL") or os.environ.get("OPENAI_TRANSCRIBE_MODEL") or DEFAULT_STT_MODEL
    prompt = os.environ.get("JMAIL_STT_PROMPT", DEFAULT_STT_PROMPT).strip()
    language = os.environ.get("JMAIL_STT_LANGUAGE", DEFAULT_STT_LANGUAGE).strip()
    captured_summary = _audio_upload_summary(audio, filename=filename, content_type=content_type)
    audio, filename, content_type = _transcode_audio_for_openai(audio, filename=filename, content_type=content_type)
    sent_summary = _audio_upload_summary(audio, filename=filename, content_type=content_type)
    body, request_content_type = _openai_multipart_body(
        audio=audio,
        filename=filename,
        content_type=content_type,
        model=model,
        prompt=prompt,
        language=language,
    )
    req = urlrequest.Request(
        "https://api.openai.com/v1/audio/transcriptions",
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": request_content_type,
        },
    )
    try:
        with urlrequest.urlopen(req, timeout=120) as response:  # noqa: S310 - user-configured API endpoint.
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace").strip()
        message = detail
        try:
            parsed = json.loads(detail)
            if isinstance(parsed, Mapping):
                error = parsed.get("error")
                if isinstance(error, Mapping):
                    message = string_value(error.get("message")) or detail
        except json.JSONDecodeError:
            pass
        raise RuntimeError(
            f"OpenAI transcription failed ({exc.code}): {message}; captured {captured_summary}; sent {sent_summary}"
        ) from exc
    except URLError as exc:
        raise RuntimeError(f"OpenAI transcription request failed: {exc.reason}") from exc
    text = string_value(payload.get("text")) if isinstance(payload, Mapping) else ""
    if not text:
        raise RuntimeError("transcription response did not include text")
    return text


def _transcribe_with_command(audio: bytes, *, filename: str) -> str:
    command = os.environ.get("JMAIL_STT_COMMAND", "").strip()
    if not command:
        return ""
    suffix = Path(filename or "note.webm").suffix or ".webm"
    with tempfile.TemporaryDirectory(prefix="jmail-stt-") as tmpdir:
        audio_path = Path(tmpdir) / f"note{suffix}"
        output_path = Path(tmpdir) / "transcript.txt"
        audio_path.write_bytes(audio)
        if "{" in command:
            command_text = command.format(audio=audio_path, output=output_path, outdir=tmpdir)
            args = shlex.split(command_text)
        else:
            args = [*shlex.split(command), str(audio_path)]
        result = subprocess.run(args, check=False, capture_output=True, text=True, timeout=600)
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or f"STT command failed with exit code {result.returncode}")
        if output_path.exists():
            text = output_path.read_text(encoding="utf-8").strip()
        else:
            text = result.stdout.strip()
        if not text:
            raise RuntimeError("STT command did not produce transcript text")
        return text


def transcribe_note_audio(audio: bytes, *, filename: str = "note.webm", content_type: str = "audio/webm") -> str:
    text = _transcribe_with_command(audio, filename=filename)
    if text:
        return text
    return _transcribe_with_openai(audio, filename=filename, content_type=content_type)


class ReviewQueueIndex:
    """Lightweight JSONL index used by the local browser UI."""

    def __init__(self, queue_path: str | Path) -> None:
        self.path = Path(queue_path).expanduser().resolve()
        self.summaries: list[dict[str, object]] = []
        self.offsets_by_case_id: dict[str, int] = {}
        self.summary: dict[str, object] = {
            "schema_version": 1,
            "case_count": 0,
            "task_counts": {},
            "source_counts": {},
            "bucket_counts": {},
        }
        self._build()

    def _increment(self, key: str, value: object) -> None:
        bucket = self.summary.setdefault(key, {})
        if not isinstance(bucket, dict):
            return
        text = string_value(value) or "unknown"
        bucket[text] = int(bucket.get(text, 0)) + 1

    def _source_keys_for_case(self, record: Mapping[str, object]) -> list[str]:
        keys: list[str] = []

        def add(value: object) -> None:
            text = string_value(value)
            if text and text not in keys:
                keys.append(text)

        for document in record.get("candidate_documents") or ():
            if isinstance(document, Mapping):
                add(document.get("source_key"))
        current_split = record.get("current_split")
        if isinstance(current_split, Mapping):
            add(current_split.get("source_key"))
        add(record.get("source_key"))
        return keys

    def _build(self) -> None:
        with self.path.open("rb") as handle:
            while True:
                offset = handle.tell()
                line = handle.readline()
                if not line:
                    break
                text = line.strip()
                if not text:
                    continue
                record = json.loads(text.decode("utf-8"))
                if not isinstance(record, dict):
                    raise ValueError(f"queue record at byte {offset} must be a JSON object")
                validate_review_case_record(record)
                case_id = string_value(record.get("case_id"))
                if case_id in self.offsets_by_case_id:
                    raise ValueError(f"duplicate case_id: {case_id}")
                summary = {
                    "queue_index": len(self.summaries),
                    "case_id": case_id,
                    "task_type": string_value(record.get("task_type")),
                    "source_key": string_value(record.get("source_key")),
                    "source_keys": self._source_keys_for_case(record),
                    "review_bucket": string_value(record.get("review_bucket")),
                    "doc_ids": list(record.get("doc_ids") or ()),
                }
                self.offsets_by_case_id[case_id] = offset
                self.summaries.append(summary)
                self._increment("task_counts", record.get("task_type"))
                self._increment("source_counts", record.get("source_key"))
                self._increment("bucket_counts", record.get("review_bucket"))
        self.summary["case_count"] = len(self.summaries)

    def filtered_indexes(
        self,
        task_filter: str = "all",
        *,
        completion_filter: str = "open",
        reviewed_case_ids: set[str] | None = None,
    ) -> list[int]:
        reviewed = reviewed_case_ids or set()
        task = task_filter or "all"
        completion = completion_filter or "open"
        indexes: list[int] = []
        for index, summary in enumerate(self.summaries):
            if task != "all" and string_value(summary.get("task_type")) != task:
                continue
            case_id = string_value(summary.get("case_id"))
            is_reviewed = case_id in reviewed
            if completion in ("open", "todo", "incomplete", "unreviewed") and is_reviewed:
                continue
            if completion in ("completed", "reviewed") and not is_reviewed:
                continue
            indexes.append(index)
        return indexes

    def page(
        self,
        *,
        task_filter: str = "all",
        completion_filter: str = "open",
        reviewed_case_ids: set[str] | None = None,
        offset: int = 0,
        limit: int = PAGE_SIZE,
    ) -> dict[str, object]:
        indexes = self.filtered_indexes(
            task_filter,
            completion_filter=completion_filter,
            reviewed_case_ids=reviewed_case_ids,
        )
        safe_offset = max(offset, 0)
        safe_limit = max(min(limit, 500), 1)
        selected_indexes = indexes[safe_offset : safe_offset + safe_limit]
        cases: list[dict[str, object]] = []
        for position, queue_index in enumerate(selected_indexes, start=safe_offset):
            cases.append({**self.summaries[queue_index], "filter_position": position})
        return {
            "filter": task_filter or "all",
            "completion_filter": completion_filter or "open",
            "offset": safe_offset,
            "limit": safe_limit,
            "total": len(indexes),
            "cases": cases,
        }

    def case_by_id(self, case_id: str) -> dict[str, object] | None:
        offset = self.offsets_by_case_id.get(case_id)
        if offset is None:
            return None
        with self.path.open("rb") as handle:
            handle.seek(offset)
            line = handle.readline()
        record = json.loads(line.decode("utf-8"))
        if not isinstance(record, dict):
            raise ValueError(f"case record must be an object: {case_id}")
        validate_review_case_record(record)
        return record


HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Jmail Review</title>
  <style>
    :root {
      color-scheme: light;
      --border: #d4dbe5;
      --ink: #172033;
      --muted: #637083;
      --bg: #f3f5f8;
      --panel: #ffffff;
      --panel-soft: #f9fafc;
      --accent: #25636b;
      --accent-weak: #e8f3f4;
      --danger: #a33a2b;
      --focus: #88b7bf;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font: 14px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      color: var(--ink);
      background: var(--bg);
    }
    .app {
      display: grid;
      grid-template-columns: minmax(300px, 380px) 1fr;
      min-height: 100vh;
    }
    aside {
      border-right: 1px solid var(--border);
      background: #fbfcfd;
      display: flex;
      flex-direction: column;
      min-width: 0;
    }
    header {
      padding: 16px;
      border-bottom: 1px solid var(--border);
    }
    h1, h2, h3 { margin: 0; letter-spacing: 0; }
    h1 { font-size: 16px; font-weight: 650; }
    h2 { font-size: 18px; margin-bottom: 7px; }
    h3 { font-size: 14px; margin-bottom: 8px; }
    .subtle { color: var(--muted); font-size: 12px; }
    .filters {
      display: grid;
      grid-template-columns: repeat(3, 1fr);
      gap: 6px;
      margin-top: 12px;
    }
    .completion-filters {
      display: grid;
      grid-template-columns: repeat(2, 1fr);
      gap: 6px;
      margin-top: 8px;
    }
    .filter-button,
    .completion-button {
      border: 1px solid var(--border);
      background: white;
      border-radius: 6px;
      padding: 6px 8px;
      color: var(--muted);
      cursor: pointer;
      min-width: 0;
    }
    .filter-button.active,
    .completion-button.active {
      border-color: var(--accent);
      background: var(--accent-weak);
      color: var(--ink);
      font-weight: 650;
    }
    .progress-wrap {
      margin-top: 12px;
    }
    .progress-track {
      height: 6px;
      border-radius: 999px;
      background: #e3e8ef;
      overflow: hidden;
      margin-top: 6px;
    }
    .progress-bar {
      height: 100%;
      width: 0%;
      background: var(--accent);
    }
    .case-list {
      overflow: auto;
      padding: 8px;
    }
    .case-button {
      width: 100%;
      border: 1px solid transparent;
      background: transparent;
      text-align: left;
      padding: 10px 11px;
      border-radius: 6px;
      cursor: pointer;
      color: inherit;
      margin-bottom: 4px;
    }
    .case-button:hover { background: #f0f3f7; }
    .case-button.active {
      border-color: var(--accent);
      background: var(--accent-weak);
    }
    .case-title-row,
    .doc-title-row {
      display: flex;
      gap: 8px;
      align-items: center;
      justify-content: space-between;
      min-width: 0;
    }
    .case-docs {
      display: flex;
      flex-wrap: wrap;
      gap: 4px;
      margin-top: 7px;
    }
    .case-title-actions {
      display: inline-flex;
      flex-wrap: wrap;
      justify-content: flex-end;
      gap: 5px;
    }
    .doc-chip {
      border: 1px solid #d8e0ea;
      background: #fff;
      border-radius: 999px;
      padding: 1px 7px;
      font-size: 11px;
      color: #38475a;
      max-width: 100%;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    main {
      overflow: auto;
      padding: 22px;
    }
    .toolbar {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
      margin-bottom: 16px;
    }
    button, input, textarea {
      font: inherit;
    }
    button.primary {
      border: 1px solid var(--accent);
      background: var(--accent);
      color: white;
      border-radius: 6px;
      padding: 8px 12px;
      cursor: pointer;
    }
    button.secondary {
      border: 1px solid var(--border);
      background: white;
      border-radius: 6px;
      padding: 8px 12px;
      cursor: pointer;
    }
    button.small {
      border: 1px solid var(--border);
      background: white;
      border-radius: 6px;
      padding: 5px 9px;
      cursor: pointer;
      font-size: 12px;
    }
    button.recording {
      border-color: var(--danger);
      color: var(--danger);
    }
    button:focus-visible,
    input:focus-visible,
    textarea:focus-visible {
      outline: 2px solid var(--focus);
      outline-offset: 2px;
    }
    section {
      border-top: 1px solid var(--border);
      padding: 16px 0;
    }
    .case-heading {
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      justify-content: space-between;
      align-items: start;
    }
    .case-heading h2 {
      overflow-wrap: anywhere;
    }
    .meta {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      margin: 8px 0 12px;
    }
    .pill {
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 2px 8px;
      font-size: 12px;
      background: white;
      color: #283341;
    }
    .source-badge {
      display: inline-flex;
      align-items: center;
      gap: 6px;
      border: 1px solid var(--border);
      border-radius: 999px;
      padding: 2px 8px 2px 3px;
      background: white;
      color: #263445;
      font-size: 12px;
      font-weight: 650;
      white-space: nowrap;
    }
    .source-icon {
      display: inline-grid;
      place-items: center;
      width: 20px;
      height: 20px;
      border-radius: 999px;
      color: white;
      font-size: 10px;
      font-weight: 750;
    }
    .source-doj .source-icon { background: #365f9b; }
    .source-house .source-icon { background: #7a5637; }
    .source-barak .source-icon { background: #8a4b73; }
    .source-yahoo .source-icon { background: #5b5aa8; }
    .source-mixed .source-icon,
    .source-unknown .source-icon { background: #657184; }
    .task-badge {
      border-radius: 999px;
      padding: 2px 8px;
      background: #edf2f7;
      color: #2f3b4b;
      font-size: 12px;
      white-space: nowrap;
    }
    .reviewed-badge {
      border: 1px solid #7bb097;
      border-radius: 999px;
      padding: 2px 8px;
      background: #e8f5ee;
      color: #245d3d;
      font-size: 12px;
      font-weight: 700;
      white-space: nowrap;
    }
    .count-badge {
      display: inline-grid;
      place-items: center;
      min-width: 24px;
      height: 24px;
      border-radius: 999px;
      padding: 0 7px;
      background: #b33f38;
      color: white;
      font-size: 12px;
      font-weight: 750;
    }
    .links {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin: 9px 0 0;
    }
    a {
      color: #075985;
      text-decoration: none;
      border-bottom: 1px solid rgba(7, 89, 133, 0.25);
    }
    .link-pill {
      display: inline-flex;
      align-items: center;
      min-height: 26px;
      border: 1px solid #c8d5e2;
      border-radius: 999px;
      padding: 3px 9px;
      background: #fff;
      color: #174763;
      font-size: 12px;
      font-weight: 650;
      text-decoration: none;
    }
    .link-pill.disabled {
      color: var(--muted);
      background: #f1f4f7;
      border-style: dashed;
    }
    .grid {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
      gap: 12px;
    }
    .cluster-grid {
      align-items: start;
      grid-template-columns: repeat(auto-fit, minmax(360px, 1fr));
    }
    .message-grid {
      grid-template-columns: 1fr;
    }
    .item {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 12px;
      min-width: 0;
    }
    .document-card {
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 14px;
      min-width: 0;
    }
    .message-card {
      background: var(--panel-soft);
      border: 1px solid #e0e6ee;
      border-radius: 8px;
      padding: 11px;
      min-width: 0;
    }
    .message-card.has-match {
      border-left: 6px solid var(--match-color);
      padding-left: 9px;
      box-shadow: inset 0 0 0 1px var(--match-border);
    }
    .message-title-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      min-width: 0;
    }
    .message-title-row h3 {
      margin-bottom: 0;
    }
    .match-legend,
    .doc-match-row {
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      align-items: center;
    }
    .match-legend {
      margin-bottom: 10px;
    }
    .doc-match-row {
      margin-top: 9px;
    }
    .email-match-badge {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      border: 1px solid var(--match-border);
      border-radius: 999px;
      padding: 2px 7px;
      background: var(--match-bg);
      color: var(--match-ink);
      font-size: 11px;
      font-weight: 750;
      white-space: nowrap;
    }
    .match-kind {
      font-weight: 650;
      color: var(--match-ink);
      opacity: 0.72;
    }
    .match-color-0 { --match-color: #236a99; --match-bg: #e8f3fb; --match-border: #9cc9e5; --match-ink: #154866; }
    .match-color-1 { --match-color: #2f7d4a; --match-bg: #e8f5ec; --match-border: #9fd0ad; --match-ink: #215a34; }
    .match-color-2 { --match-color: #9a6b17; --match-bg: #fbf1d8; --match-border: #dfc271; --match-ink: #6c4b10; }
    .match-color-3 { --match-color: #8056a6; --match-bg: #f1eafb; --match-border: #c5ace0; --match-ink: #573878; }
    .match-color-4 { --match-color: #a3463d; --match-bg: #faecea; --match-border: #dda7a0; --match-ink: #763029; }
    .match-color-5 { --match-color: #147684; --match-bg: #e4f5f7; --match-border: #8dcbd2; --match-ink: #0f5660; }
    .match-color-6 { --match-color: #697a27; --match-bg: #f0f4dc; --match-border: #bccb76; --match-ink: #4b591a; }
    .match-color-7 { --match-color: #9a4778; --match-bg: #faeaf4; --match-border: #dba8c8; --match-ink: #713056; }
    .field-list {
      display: grid;
      gap: 4px;
      margin: 10px 0;
    }
    .field-row {
      display: grid;
      grid-template-columns: 72px 1fr;
      gap: 8px;
      min-width: 0;
    }
    .field-row strong {
      color: var(--muted);
      font-weight: 650;
    }
    details {
      margin-top: 8px;
    }
    summary {
      cursor: pointer;
      color: var(--muted);
      font-size: 12px;
    }
    table {
      border-collapse: collapse;
      width: 100%;
      margin-top: 8px;
      background: white;
      border: 1px solid var(--border);
    }
    th, td {
      border-bottom: 1px solid var(--border);
      padding: 7px 8px;
      text-align: left;
      vertical-align: top;
    }
    th {
      background: #f5f7fa;
      color: #405064;
      font-size: 12px;
    }
    pre {
      white-space: pre-wrap;
      overflow-wrap: anywhere;
      background: #f4f6f8;
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 10px;
      max-height: 360px;
      overflow: auto;
      margin: 8px 0 0;
    }
    label.option {
      display: flex;
      gap: 8px;
      align-items: flex-start;
      padding: 8px 0;
    }
    .option-text {
      display: grid;
      gap: 2px;
    }
    textarea, input[type="text"] {
      width: 100%;
      border: 1px solid var(--border);
      border-radius: 6px;
      padding: 8px;
      background: white;
    }
    textarea { min-height: 88px; resize: vertical; }
    .note-toolbar {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      align-items: center;
      margin: 6px 0;
    }
    .status { min-height: 20px; color: var(--muted); }
    .error { color: var(--danger); }
    @media (max-width: 780px) {
      .app { grid-template-columns: 1fr; }
      aside { max-height: 40vh; border-right: 0; border-bottom: 1px solid var(--border); }
      main { padding: 14px; }
    }
  </style>
</head>
<body>
  <div class="app">
    <aside>
      <header>
        <h1>Jmail Review</h1>
        <div id="summary" class="subtle">Loading queue...</div>
        <div class="filters" role="group" aria-label="Case type filter">
          <button class="filter-button active" type="button" data-filter="all">All</button>
          <button class="filter-button" type="button" data-filter="split_boundary">Split</button>
          <button class="filter-button" type="button" data-filter="duplicate_cluster">Cluster</button>
        </div>
        <div class="completion-filters" role="group" aria-label="Completion filter">
          <button class="completion-button active" type="button" data-completion="open">Open</button>
          <button class="completion-button" type="button" data-completion="completed">Completed</button>
        </div>
        <div class="progress-wrap">
          <div id="progressText" class="subtle">Loading cases...</div>
          <div class="progress-track"><div id="progressBar" class="progress-bar"></div></div>
        </div>
      </header>
      <div id="caseList" class="case-list"></div>
    </aside>
    <main>
      <div class="toolbar">
        <button class="secondary" id="prevBtn" type="button">Previous</button>
        <button class="secondary" id="nextBtn" type="button">Next</button>
        <span id="status" class="status">Loading queue...</span>
      </div>
      <div id="caseView"><div class="item"><strong>Loading queue</strong><div class="subtle">Indexing cases and loading the first page.</div></div></div>
    </main>
  </div>
  <script>
    let summaries = [];
    let decisions = {};
    let activeFilter = "all";
    let completionFilter = "open";
    let pageOffset = 0;
    let pageLimit = 100;
    let pageTotal = 0;
    let activePosition = 0;
    let currentCase = null;
    let overallSummary = {case_count: 0};
    let noteRecorder = null;
    let noteRecorderStream = null;
    let noteChunks = [];

    const $ = (id) => document.getElementById(id);
    const escapeHtml = (value) => String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
    const escapeAttr = escapeHtml;

    function asList(value) {
      return Array.isArray(value) ? value : [];
    }

    function sourceInfo(sourceKey) {
      const key = String(sourceKey || "").toLowerCase();
      if (key.includes("doj") || key.includes("efta")) {
        return {label: "DOJ", icon: "D", className: "source-doj"};
      }
      if (key.includes("house")) {
        return {label: "HOUSE", icon: "H", className: "source-house"};
      }
      if (key.includes("barak") || key.includes("ehud")) {
        return {label: "BARAK", icon: "B", className: "source-barak"};
      }
      if (key.includes("yahoo") || key.includes("jeeproject")) {
        return {label: "YAHOO", icon: "Y", className: "source-yahoo"};
      }
      if (key.includes("mixed")) {
        return {label: "MIXED", icon: "M", className: "source-mixed"};
      }
      return {label: "UNKNOWN", icon: "?", className: "source-unknown"};
    }

    function sourceBadge(sourceKey) {
      const info = sourceInfo(sourceKey);
      return `
        <span class="source-badge ${escapeAttr(info.className)}" title="${escapeAttr(sourceKey || info.label)}">
          <span class="source-icon">${escapeHtml(info.icon)}</span>
          ${escapeHtml(info.label)}
        </span>
      `;
    }

    function caseSourceKeys(caseRecord) {
      if (Array.isArray(caseRecord.source_keys) && caseRecord.source_keys.length) {
        return caseRecord.source_keys;
      }
      const keys = [];
      function add(sourceKey) {
        const value = String(sourceKey || "").trim();
        if (value && !keys.includes(value)) {
          keys.push(value);
        }
      }
      asList(caseRecord.candidate_documents).forEach((doc) => add(doc.source_key));
      if (caseRecord.current_split && caseRecord.current_split.source_key) {
        add(caseRecord.current_split.source_key);
      }
      if (!keys.length) {
        add(caseRecord.source_key);
      }
      return keys;
    }

    function sourceBadgesForCase(caseRecord) {
      return caseSourceKeys(caseRecord).slice(0, 3).map(sourceBadge).join("");
    }

    function taskLabel(taskType) {
      if (taskType === "duplicate_cluster") {
        return "Cluster";
      }
      if (taskType === "split_boundary") {
        return "Split";
      }
      return "Case";
    }

    function sectionTitle(caseRecord) {
      return caseRecord.task_type === "duplicate_cluster" ? "Current Duplicate Cluster" : "Current Document Splits";
    }

    function normalizeDocId(value, sourceKey = "") {
      const raw = String(value || "").trim().replace(/::sanitized:\\d+$/i, "");
      if (!raw) {
        return "";
      }
      const efta = raw.match(/efta\\d+/i);
      if (efta) {
        return efta[0].toUpperCase();
      }
      const lower = raw.toLowerCase();
      if (lower.startsWith("house_oversight_")) {
        return `HOUSE ${raw.slice("house_oversight_".length).replace(/[_-]+/g, " ").toUpperCase()}`;
      }
      if (String(sourceKey || "").match(/yahoo|barak|jeeproject|ehud/i)) {
        return "";
      }
      if (/^[a-f0-9]{16,}$/i.test(raw.replace(/[-_]/g, ""))) {
        return "";
      }
      return raw;
    }

    function displayDocIds(docIds, sourceKey, limit = 4) {
      const values = [];
      for (const docId of asList(docIds)) {
        const label = normalizeDocId(docId, sourceKey);
        if (label && !values.includes(label)) {
          values.push(label);
        }
      }
      return values.slice(0, limit).map((label) => `<span class="doc-chip">${escapeHtml(label)}</span>`).join("");
    }

    function primaryDocLabel(caseRecord) {
      const docs = asList(caseRecord.doc_ids);
      for (const docId of docs) {
        const label = normalizeDocId(docId, caseRecord.source_key);
        if (label) {
          return label;
        }
      }
      return taskLabel(caseRecord.task_type);
    }

    function nativeSourceLabel(ref, sourceKey) {
      const type = String(ref.type || "");
      const value = String(ref.value || "");
      const lower = value.toLowerCase();
      if (type === "source_pdf_lookup_required") {
        return "Source unavailable";
      }
      if (lower.includes("filestein")) {
        return "Filestein";
      }
      return sourceInfo(sourceKey).label === "UNKNOWN" ? "Source" : sourceInfo(sourceKey).label;
    }

    function refLinks(doc) {
      const refs = [];
      const seen = new Set();
      const sourceKey = doc.source_key || "";
      function add(ref) {
        const value = String(ref.value || "");
        const type = String(ref.type || "");
        const key = `${type}:${value}`;
        if (!type || seen.has(key)) {
          return;
        }
        seen.add(key);
        refs.push(ref);
      }
      if (doc.jmail_url) {
        add({type: "jmail_url", label: "Jmail", value: doc.jmail_url});
      }
      asList(doc.source_refs).forEach(add);
      const hasNative = refs.some((ref) => ref.type && ref.type !== "jmail_url");
      const links = refs.map((ref) => {
        const value = String(ref.value || "");
        const isUrl = value.startsWith("http://") || value.startsWith("https://");
        const label = ref.type === "jmail_url" ? "Jmail" : nativeSourceLabel(ref, sourceKey);
        if (isUrl) {
          return `<a class="link-pill" href="${escapeAttr(value)}" target="_blank" rel="noreferrer">${escapeHtml(label)}</a>`;
        }
        return `<span class="link-pill disabled" title="${escapeAttr(value)}">${escapeHtml(label)}</span>`;
      });
      if (!hasNative) {
        links.push(`<span class="link-pill disabled">Source unavailable</span>`);
      }
      return links.join("");
    }

    function normalizeMatchValue(value) {
      return String(value || "")
        .toLowerCase()
        .replace(/&[a-z0-9#]+;/g, " ")
        .replace(/[^a-z0-9@.]+/g, " ")
        .replace(/\\s+/g, " ")
        .trim();
    }

    function exactMessageKey(message) {
      const sender = normalizeMatchValue(message.sender);
      const subject = normalizeMatchValue(message.subject);
      const sentAt = normalizeMatchValue(message.sent_at);
      const body = normalizeMatchValue(message.body_preview);
      if (!subject && !body) {
        return "";
      }
      return [sender, subject, sentAt, body].join("|");
    }

    function nearMessageKey(message) {
      const subject = normalizeMatchValue(message.subject);
      const body = normalizeMatchValue(message.body_preview);
      if (body.length < 16 && subject.length < 8) {
        return "";
      }
      return [subject.slice(0, 180), body.slice(0, 360)].join("|");
    }

    function collectMessageGroups(documents, keyFn, excluded = new Set()) {
      const buckets = new Map();
      asList(documents).forEach((doc, docIndex) => {
        asList(doc.messages).forEach((message, messageIndex) => {
          const itemKey = `${docIndex}:${messageIndex}`;
          if (excluded.has(itemKey)) {
            return;
          }
          const matchKey = keyFn(message);
          if (!matchKey) {
            return;
          }
          if (!buckets.has(matchKey)) {
            buckets.set(matchKey, []);
          }
          buckets.get(matchKey).push({docIndex, messageIndex, itemKey});
        });
      });
      return Array.from(buckets.values()).filter((items) => {
        const docIndexes = new Set(items.map((item) => item.docIndex));
        return items.length > 1 && docIndexes.size > 1;
      });
    }

    function buildEmailAlignment(documents) {
      const groups = [];
      const matches = new Map();
      const used = new Set();

      function addGroups(candidateGroups, matchType) {
        const sorted = candidateGroups.sort((left, right) => {
          const leftDocs = new Set(left.map((item) => item.docIndex)).size;
          const rightDocs = new Set(right.map((item) => item.docIndex)).size;
          return rightDocs - leftDocs || right.length - left.length;
        });
        for (const items of sorted) {
          if (groups.length >= 12) {
            break;
          }
          const group = {
            label: `M${groups.length + 1}`,
            matchType,
            colorIndex: groups.length % 8,
            messageCount: items.length,
            documentCount: new Set(items.map((item) => item.docIndex)).size,
          };
          groups.push(group);
          items.forEach((item) => {
            used.add(item.itemKey);
            matches.set(item.itemKey, group);
          });
        }
      }

      addGroups(collectMessageGroups(documents, exactMessageKey), "exact");
      addGroups(collectMessageGroups(documents, nearMessageKey, used), "near");
      return {groups, matches};
    }

    function emailMatchBadge(match) {
      const kind = match.matchType === "exact" ? "exact" : "near";
      const title = kind === "exact"
        ? "Same sender, subject, date, and body preview across documents."
        : "Same subject and body preview across documents; metadata may differ.";
      return `
        <span class="email-match-badge match-color-${escapeAttr(match.colorIndex)}" title="${escapeAttr(title)}">
          <span>${escapeHtml(match.label)}</span>
          <span class="match-kind">${escapeHtml(kind)}</span>
        </span>
      `;
    }

    function renderMatchLegend(alignment) {
      if (!alignment.groups.length) {
        return "";
      }
      return `
        <div class="match-legend">
          <span class="subtle">Email matches</span>
          ${alignment.groups.map(emailMatchBadge).join("")}
        </div>
      `;
    }

    function documentMatchBadges(doc, alignment, docIndex) {
      if (!alignment) {
        return "";
      }
      const seen = new Set();
      const badges = [];
      asList(doc.messages).forEach((message, messageIndex) => {
        const match = alignment.matches.get(`${docIndex}:${messageIndex}`);
        if (match && !seen.has(match.label)) {
          seen.add(match.label);
          badges.push(emailMatchBadge(match));
        }
      });
      return badges.join("");
    }

    function renderMessages(messages, alignment = null, docIndex = 0) {
      return asList(messages).map((message, index) => {
        const match = alignment ? alignment.matches.get(`${docIndex}:${index}`) : null;
        const matchClass = match ? ` has-match match-color-${match.colorIndex}` : "";
        return `
        <div class="message-card${matchClass}">
          <div class="message-title-row">
            <h3>Message ${index + 1}</h3>
            ${match ? emailMatchBadge(match) : ""}
          </div>
          <div class="field-list">
            <div class="field-row"><strong>From</strong><span>${escapeHtml(message.sender || "Unknown")}</span></div>
            <div class="field-row"><strong>Subject</strong><span>${escapeHtml(message.subject || "No subject")}</span></div>
            <div class="field-row"><strong>Date</strong><span>${escapeHtml(message.sent_at || "Unknown")}</span></div>
          </div>
          <pre>${escapeHtml(message.body_preview)}</pre>
          <details>
            <summary>Technical details</summary>
            <div class="subtle">row ${escapeHtml(message.row_id)} | index ${escapeHtml(message.message_index)}</div>
          </details>
        </div>
      `;
      }).join("");
    }

    function renderDocument(doc, alignment = null, docIndex = 0) {
      const docLabel = normalizeDocId(doc.doc_id, doc.source_key);
      const matchBadges = documentMatchBadges(doc, alignment, docIndex);
      return `
        <div class="document-card">
          <div class="doc-title-row">
            <div>
              ${sourceBadge(doc.source_key)}
              ${docLabel ? `<span class="doc-chip">${escapeHtml(docLabel)}</span>` : ""}
            </div>
            <span class="count-badge" title="Message count">${escapeHtml(doc.message_count || asList(doc.messages).length)}</span>
          </div>
          ${matchBadges ? `<div class="doc-match-row">${matchBadges}</div>` : ""}
          <div class="links">${refLinks(doc)}</div>
          <div class="field-list">
            <div class="field-row"><strong>First date</strong><span>${escapeHtml(doc.earliest_sent_at || "Unknown")}</span></div>
            <div class="field-row"><strong>Last date</strong><span>${escapeHtml(doc.latest_sent_at || "Unknown")}</span></div>
          </div>
          <div class="grid message-grid">${renderMessages(doc.messages, alignment, docIndex)}</div>
        </div>
      `;
    }

    function renderCurrentSplit(caseRecord) {
      if (caseRecord.task_type === "duplicate_cluster") {
        const documents = asList(caseRecord.candidate_documents);
        const alignment = buildEmailAlignment(documents);
        return `
          ${renderMatchLegend(alignment)}
          <div class="grid cluster-grid">
            ${documents.map((doc, index) => renderDocument(doc, alignment, index)).join("")}
          </div>
        `;
      }
      const split = caseRecord.current_split || {};
      return `<div class="grid">${renderDocument(split)}</div>`;
    }

    function renderProposals(caseRecord) {
      const proposals = asList(caseRecord.proposed_splits);
      if (!proposals.length) {
        return `<div class="item">${escapeHtml(caseRecord.hypothesis)}</div>`;
      }
      return proposals.map((proposal) => `
        <label class="option">
          <input type="radio" name="proposal" value="${escapeHtml(proposal.proposal_id)}" checked>
          <span class="option-text">
            <strong>${escapeHtml(proposal.label)}</strong>
            <span class="subtle">Lines ${escapeHtml(proposal.line_start)}-${escapeHtml(proposal.line_end)} in ${escapeHtml(normalizeDocId(proposal.doc_id, caseRecord.source_key) || proposal.doc_id)}</span>
          </span>
        </label>
        <div class="item">
          <div class="meta">
            <span class="pill">candidate ${escapeHtml(proposal.candidate_index)}</span>
            <span class="pill">lines ${escapeHtml(proposal.line_start)}-${escapeHtml(proposal.line_end)}</span>
          </div>
          <div class="field-list">
            <div class="field-row"><strong>From</strong><span>${escapeHtml(proposal.parsed_from || "Unknown")}</span></div>
            <div class="field-row"><strong>Subject</strong><span>${escapeHtml(proposal.parsed_subject || "No subject")}</span></div>
            <div class="field-row"><strong>Date</strong><span>${escapeHtml(proposal.parsed_date || "Unknown")}</span></div>
          </div>
          <pre>${escapeHtml([proposal.snippet_before, proposal.snippet_after].filter(Boolean).join("\\n--- candidate ---\\n"))}</pre>
          <details>
            <summary>Technical details</summary>
            <div class="subtle">row ${escapeHtml(proposal.row_id)} | proposal ${escapeHtml(proposal.proposal_id)}</div>
          </details>
        </div>
      `).join("");
    }

    function renderEvidence(caseRecord) {
      const evidence = caseRecord.evidence || {};
      const proposals = asList(caseRecord.proposed_splits);
      if (caseRecord.task_type === "split_boundary") {
        const proposal = proposals[0] || {};
        const reasons = asList(evidence.reason_codes).map((reason) => `<li>${escapeHtml(reason.replaceAll("_", " "))}</li>`).join("");
        return `
          <section>
            <h2>Evidence Summary</h2>
            <ul>
              ${evidence.severity ? `<li>Detector severity: ${escapeHtml(evidence.severity)}.</li>` : ""}
              ${evidence.evidence_score ? `<li>Evidence score: ${escapeHtml(evidence.evidence_score)}.</li>` : ""}
              ${reasons || "<li>No detector reason codes were recorded.</li>"}
              ${evidence.likely_already_split === "True" ? "<li>A related split may already exist elsewhere in the cluster.</li>" : ""}
              ${asList(evidence.cluster_match_doc_ids).length ? `<li>Related cluster documents: ${escapeHtml(asList(evidence.cluster_match_doc_ids).map((docId) => normalizeDocId(docId, caseRecord.source_key) || docId).join(", "))}.</li>` : ""}
            </ul>
            <h3>Key Fields</h3>
            <table>
              <thead><tr><th>Field</th><th>Current document</th><th>Proposed boundary</th></tr></thead>
              <tbody>
                <tr><td>From</td><td>${escapeHtml(evidence.source_sender || "")}</td><td>${escapeHtml(proposal.parsed_from || "")}</td></tr>
                <tr><td>Subject</td><td>${escapeHtml(evidence.source_subject || "")}</td><td>${escapeHtml(proposal.parsed_subject || "")}</td></tr>
                <tr><td>Date</td><td></td><td>${escapeHtml(proposal.parsed_date || "")}</td></tr>
              </tbody>
            </table>
            <details>
              <summary>View raw evidence</summary>
              <pre>${escapeHtml(JSON.stringify(evidence, null, 2))}</pre>
            </details>
          </section>
        `;
      }
      return `
        <section>
          <h2>Evidence Summary</h2>
          <table>
            <tbody>
              <tr><th>Cluster</th><td>${escapeHtml(evidence.cluster_id || "")}</td></tr>
              <tr><th>Cluster size</th><td>${escapeHtml(evidence.cluster_size || "")}</td></tr>
              <tr><th>Source document count</th><td>${escapeHtml(evidence.source_doc_count || "")}</td></tr>
              <tr><th>Omitted from view</th><td>${escapeHtml(evidence.omitted_member_count || 0)}</td></tr>
              <tr><th>Top subjects</th><td>${escapeHtml(evidence.top_subjects || "")}</td></tr>
              <tr><th>Top senders</th><td>${escapeHtml(evidence.top_senders || "")}</td></tr>
            </tbody>
          </table>
          <details>
            <summary>View raw evidence</summary>
            <pre>${escapeHtml(JSON.stringify(evidence, null, 2))}</pre>
          </details>
        </section>
      `;
    }

    function renderDecisionForm(caseRecord) {
      const latest = decisions[caseRecord.case_id] || {};
      const isCluster = caseRecord.task_type === "duplicate_cluster";
      const identicalEmailSetControl = isCluster ? `
        <label class="option">
          <input id="identicalEmailSets" type="checkbox" ${latest.documents_have_identical_emails ? "checked" : ""}>
          <span class="option-text">
            <strong>Documents are identical email sets</strong>
            <span class="subtle">Check this only when every document contains the same emails. Leave it unchecked when one document has more/fewer emails or a different subset from the same thread.</span>
          </span>
        </label>
      ` : "";
      const noteHelp = isCluster
        ? "If the cluster is correct but the documents are not identical email sets, note whether one document has more/fewer emails or a different subset of the same thread."
        : "Describe what appears wrong, the correct split, and what extra context should be checked.";
      const options = asList(caseRecord.decision_options).map((option, index) => {
        const checked = latest.decision ? latest.decision === option.value : index === 0;
        return `
          <label class="option" title="${escapeAttr(option.description || "")}">
            <input type="radio" name="decision" value="${escapeHtml(option.value)}" ${checked ? "checked" : ""}>
            <span class="option-text">
              <strong>${escapeHtml(option.label)}</strong>
              <span class="subtle">${escapeHtml(option.description || "")}</span>
            </span>
          </label>
        `;
      }).join("");
      return `
        <section>
          <h2>Decision</h2>
          ${latest.decision ? `<div class="subtle">Latest: ${escapeHtml(latest.decision)} at ${escapeHtml(latest.reviewed_at)}</div>` : ""}
          <div>${options}</div>
          ${identicalEmailSetControl}
          <label class="option">Reviewer <input id="reviewer" type="text" value="${escapeHtml(latest.reviewer || "")}"></label>
          <div>
            <label for="note"><strong>Reviewer note</strong></label>
            <div class="subtle">${escapeHtml(noteHelp)}</div>
            <div class="note-toolbar">
              <button class="small" id="recordNoteBtn" type="button">Microphone</button>
              <span id="recordNoteStatus" class="subtle"></span>
            </div>
            <textarea id="note">${escapeHtml(latest.note || "")}</textarea>
          </div>
          <label class="option"><input id="recommendReocr" type="checkbox" ${latest.recommend_reocr ? "checked" : ""}> <span class="option-text"><strong>Recommend re-OCR</strong><span class="subtle">Use when OCR/source quality should be inspected for any decision.</span></span></label>
          <button class="primary" type="button" id="saveBtn">Save decision</button>
        </section>
      `;
    }

    function renderCaseView(caseRecord) {
      const latest = decisions[caseRecord.case_id] || {};
      $("caseView").innerHTML = `
        <div class="case-heading">
          <div>
            <h2>${escapeHtml(taskLabel(caseRecord.task_type))}: ${escapeHtml(primaryDocLabel(caseRecord))}</h2>
            <div class="subtle">${escapeHtml(caseRecord.review_question)}</div>
          </div>
          <div class="meta">${sourceBadgesForCase(caseRecord)}</div>
        </div>
        <div class="meta">
          <span class="task-badge">${escapeHtml(taskLabel(caseRecord.task_type))}</span>
          <span class="pill">${escapeHtml(caseRecord.review_bucket)}</span>
          ${latest.decision ? `<span class="reviewed-badge" title="${escapeAttr(latest.reviewed_at || "")}">Reviewed</span><span class="pill">${escapeHtml(latest.decision)}</span>` : ""}
        </div>
        <details>
          <summary>Technical case id</summary>
          <div class="subtle">${escapeHtml(caseRecord.case_id)}</div>
        </details>
        <section>
          <h2>${escapeHtml(sectionTitle(caseRecord))}</h2>
          ${renderCurrentSplit(caseRecord)}
        </section>
        <section>
          <h2>Hypothesis</h2>
          <p>${escapeHtml(caseRecord.hypothesis)}</p>
          ${renderProposals(caseRecord)}
        </section>
        ${renderEvidence(caseRecord)}
        ${renderDecisionForm(caseRecord)}
      `;
      $("saveBtn").addEventListener("click", () => saveDecision(caseRecord));
      setupNoteRecorder();
      updateProgress();
    }

    async function renderCase(summary) {
      if (!summary) {
        currentCase = null;
        const bucketLabel = completionFilter === "completed" ? "completed" : "open";
        $("caseView").innerHTML = `<p>No ${escapeHtml(bucketLabel)} cases match this filter.</p>`;
        $("status").textContent = "";
        updateProgress();
        return;
      }
      activePosition = Number(summary.filter_position || 0);
      document.querySelectorAll(".case-button").forEach((button) => {
        button.classList.toggle("active", Number(button.dataset.position || -1) === activePosition);
      });
      $("status").textContent = "Loading case...";
      $("status").classList.remove("error");
      const response = await fetch(`/api/case?case_id=${encodeURIComponent(summary.case_id)}`);
      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.error || "Case load failed");
      }
      currentCase = data.case;
      $("status").textContent = "";
      renderCaseView(currentCase);
    }

    function renderList() {
      $("caseList").innerHTML = summaries.map((caseRecord) => {
        const docs = displayDocIds(caseRecord.doc_ids, caseRecord.source_key);
        const latest = decisions[caseRecord.case_id] || null;
        return `
        <button type="button" class="case-button ${latest ? "reviewed" : ""}" data-position="${escapeAttr(caseRecord.filter_position)}">
          <div class="case-title-row">
            <span>${sourceBadgesForCase(caseRecord)}</span>
            <span class="case-title-actions">
              ${latest ? `<span class="reviewed-badge">Reviewed</span>` : ""}
              <span class="task-badge">${escapeHtml(taskLabel(caseRecord.task_type))}</span>
            </span>
          </div>
          <div class="subtle">${escapeHtml(caseRecord.review_bucket)}</div>
          ${docs ? `<div class="case-docs">${docs}</div>` : ""}
        </button>
      `;
      }).join("");
      document.querySelectorAll(".case-button").forEach((button) => {
        button.addEventListener("click", () => {
          const position = Number(button.dataset.position || 0);
          const summary = summaries.find((item) => Number(item.filter_position || 0) === position);
          renderCase(summary).catch(showError);
        });
      });
    }

    function updateProgress() {
      const reviewed = Object.keys(decisions).length;
      const shownPosition = pageTotal ? activePosition + 1 : 0;
      const pageStart = pageTotal ? pageOffset + 1 : 0;
      const pageEnd = pageOffset + summaries.length;
      const bucketLabel = completionFilter === "completed" ? "Completed" : "Open";
      $("progressText").textContent = `${bucketLabel}: ${shownPosition} of ${pageTotal} | page ${pageStart}-${pageEnd} | ${reviewed} completed total`;
      $("progressBar").style.width = pageTotal ? `${Math.round((shownPosition / pageTotal) * 100)}%` : "0%";
      $("summary").textContent = `${overallSummary.case_count || 0} cases indexed | ${reviewed} completed`;
    }

    async function moveCase(delta) {
      if (!pageTotal) {
        return;
      }
      const nextPosition = Math.max(0, Math.min(activePosition + delta, pageTotal - 1));
      if (nextPosition < pageOffset || nextPosition >= pageOffset + summaries.length) {
        const nextOffset = Math.floor(nextPosition / pageLimit) * pageLimit;
        await loadPage(nextOffset, nextPosition);
        return;
      }
      const summary = summaries.find((item) => Number(item.filter_position || 0) === nextPosition);
      await renderCase(summary);
    }

    function appendNoteText(text) {
      const note = $("note");
      const transcript = String(text || "").trim();
      if (!note || !transcript) {
        return;
      }
      const prefix = note.value.trim() ? "\\n\\n" : "";
      note.value = `${note.value}${prefix}${transcript}`;
      note.focus();
    }

    function stopNoteRecording() {
      if (noteRecorder && noteRecorder.state !== "inactive") {
        noteRecorder.stop();
      }
    }

    function preferredNoteMimeType() {
      const candidates = [
        "audio/webm;codecs=opus",
        "audio/webm",
        "audio/mp4",
        "audio/mpeg",
        "audio/wav",
      ];
      if (!window.MediaRecorder || !MediaRecorder.isTypeSupported) {
        return "";
      }
      return candidates.find((mimeType) => MediaRecorder.isTypeSupported(mimeType)) || "";
    }

    function noteAudioFilename(mimeType) {
      const value = String(mimeType || "").toLowerCase();
      if (value.includes("webm")) {
        return "review-note.webm";
      }
      if (value.includes("mp4")) {
        return "review-note.m4a";
      }
      if (value.includes("mpeg")) {
        return "review-note.mp3";
      }
      if (value.includes("wav")) {
        return "review-note.wav";
      }
      if (value.includes("ogg")) {
        return "review-note.ogg";
      }
      return "review-note.webm";
    }

    async function transcribeNoteBlob(blob) {
      const form = new FormData();
      form.append("audio", blob, noteAudioFilename(blob.type));
      const response = await fetch("/api/transcribe-note", {method: "POST", body: form});
      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.error || "Transcription failed");
      }
      appendNoteText(data.text || "");
    }

    function setupNoteRecorder() {
      const button = $("recordNoteBtn");
      const label = $("recordNoteStatus");
      if (!button || !label) {
        return;
      }
      button.addEventListener("click", async () => {
        try {
          if (noteRecorder && noteRecorder.state === "recording") {
            stopNoteRecording();
            return;
          }
          if (!navigator.mediaDevices || !window.MediaRecorder) {
            throw new Error("Microphone recording is not supported in this browser");
          }
          noteChunks = [];
          noteRecorderStream = await navigator.mediaDevices.getUserMedia({audio: true});
          const mimeType = preferredNoteMimeType();
          noteRecorder = new MediaRecorder(noteRecorderStream, mimeType ? {mimeType} : undefined);
          noteRecorder.addEventListener("dataavailable", (event) => {
            if (event.data && event.data.size) {
              noteChunks.push(event.data);
            }
          });
          noteRecorder.addEventListener("stop", async () => {
            button.textContent = "Microphone";
            button.classList.remove("recording");
            noteRecorderStream?.getTracks().forEach((track) => track.stop());
            noteRecorderStream = null;
            const blob = new Blob(noteChunks, {type: noteRecorder.mimeType || "audio/webm"});
            if (!blob.size) {
              label.textContent = "No audio captured";
              return;
            }
            label.textContent = "Transcribing...";
            try {
              await transcribeNoteBlob(blob);
              label.textContent = "Transcript added";
            } catch (error) {
              label.textContent = error.message || String(error);
              $("status").textContent = label.textContent;
              $("status").classList.add("error");
            }
          });
          noteRecorder.start();
          button.textContent = "Stop";
          button.classList.add("recording");
          label.textContent = "Recording note feedback";
        } catch (error) {
          label.textContent = error.message || String(error);
          $("status").textContent = label.textContent;
          $("status").classList.add("error");
        }
      });
    }

    async function saveDecision(caseRecord) {
      const decision = document.querySelector("input[name=decision]:checked")?.value || "";
      const selected = document.querySelector("input[name=proposal]:checked")?.value || "";
      const payload = {
        case_id: caseRecord.case_id,
        decision,
        selected_proposal_id: selected,
        reviewer: $("reviewer").value,
        note: $("note").value,
        documents_have_identical_emails: caseRecord.task_type === "duplicate_cluster" ? $("identicalEmailSets").checked : false,
        recommend_reocr: $("recommendReocr").checked,
      };
      $("status").textContent = "Saving...";
      $("status").classList.remove("error");
      const response = await fetch("/api/decision", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(payload),
      });
      const data = await response.json();
      if (!response.ok) {
        $("status").textContent = data.error || "Save failed";
        $("status").classList.add("error");
        return;
      }
      decisions[caseRecord.case_id] = data.record;
      $("status").textContent = "Saved";
      if (completionFilter === "open") {
        await loadPage(pageOffset, activePosition);
        return;
      }
      await loadPage(pageOffset, activePosition);
    }

    function showError(error) {
      const message = error.message || String(error);
      $("status").textContent = message;
      $("status").classList.add("error");
      if (!currentCase) {
        $("caseView").innerHTML = `<div class="item"><strong>Could not load review queue</strong><p class="error">${escapeHtml(message)}</p></div>`;
      }
    }

    async function loadPage(offset = 0, preferredPosition = offset) {
      $("status").textContent = "Loading queue page...";
      $("status").classList.remove("error");
      const response = await fetch(`/api/cases?filter=${encodeURIComponent(activeFilter)}&completion=${encodeURIComponent(completionFilter)}&offset=${offset}&limit=${pageLimit}`);
      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.error || "Queue page load failed");
      }
      summaries = data.cases || [];
      pageOffset = Number(data.offset || 0);
      pageLimit = Number(data.limit || pageLimit);
      pageTotal = Number(data.total || 0);
      if (!summaries.length && pageTotal > 0 && pageOffset > 0) {
        const nextOffset = Math.max(0, Math.floor((pageTotal - 1) / pageLimit) * pageLimit);
        await loadPage(nextOffset, Math.min(Number(preferredPosition ?? nextOffset), pageTotal - 1));
        return;
      }
      activePosition = Math.min(Math.max(Number(preferredPosition ?? pageOffset), 0), Math.max(pageTotal - 1, 0));
      renderList();
      const target = summaries.find((item) => Number(item.filter_position || 0) === activePosition) || summaries[0];
      await renderCase(target);
    }

    async function loadState() {
      const response = await fetch("/api/state");
      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.error || "State load failed");
      }
      overallSummary = data.summary || {case_count: 0};
      decisions = data.decisions || {};
      await loadPage(0, 0);
    }

    document.querySelectorAll(".filter-button").forEach((button) => {
      button.addEventListener("click", () => {
        activeFilter = button.dataset.filter || "all";
        document.querySelectorAll(".filter-button").forEach((item) => item.classList.toggle("active", item === button));
        loadPage(0, 0).catch(showError);
      });
    });
    document.querySelectorAll(".completion-button").forEach((button) => {
      button.addEventListener("click", () => {
        completionFilter = button.dataset.completion || "open";
        document.querySelectorAll(".completion-button").forEach((item) => item.classList.toggle("active", item === button));
        loadPage(0, 0).catch(showError);
      });
    });
    $("prevBtn").addEventListener("click", () => moveCase(-1).catch(showError));
    $("nextBtn").addEventListener("click", () => moveCase(1).catch(showError));
    loadState().catch(showError);
  </script>
</body>
</html>
"""


def _json_response(handler: BaseHTTPRequestHandler, status: int, payload: Mapping[str, object]) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _html_response(handler: BaseHTTPRequestHandler) -> None:
    body = HTML.encode("utf-8")
    handler.send_response(HTTPStatus.OK)
    handler.send_header("Content-Type", "text/html; charset=utf-8")
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def make_review_handler(queue_path: str | Path, decisions_path: str | Path = DEFAULT_REVIEW_DECISIONS_PATH):
    queue_file = Path(queue_path).expanduser().resolve()
    decisions_file = Path(decisions_path).expanduser().resolve()
    queue_index = ReviewQueueIndex(queue_file)

    class ReviewHandler(BaseHTTPRequestHandler):
        server_version = "JmailReview/1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib signature
            return

        def do_GET(self) -> None:  # noqa: N802 - stdlib hook
            parsed = urlparse(self.path)
            if parsed.path == "/":
                _html_response(self)
                return
            if parsed.path == "/api/state":
                try:
                    decisions = latest_review_decisions_by_case(decisions_file, missing_ok=True)
                except Exception as exc:  # pragma: no cover - HTTP boundary
                    _json_response(self, HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})
                    return
                _json_response(
                    self,
                    HTTPStatus.OK,
                    {
                        "queue_path": str(queue_file),
                        "decisions_path": str(decisions_file),
                        "summary": queue_index.summary,
                        "decisions": decisions,
                    },
                )
                return
            if parsed.path == "/api/cases":
                query = parse_qs(parsed.query)
                task_filter = string_value((query.get("filter") or ["all"])[0]) or "all"
                completion_filter = string_value((query.get("completion") or ["open"])[0]) or "open"
                try:
                    offset = int(string_value((query.get("offset") or ["0"])[0]) or 0)
                    limit = int(string_value((query.get("limit") or [str(PAGE_SIZE)])[0]) or PAGE_SIZE)
                    decisions = latest_review_decisions_by_case(decisions_file, missing_ok=True)
                    page = queue_index.page(
                        task_filter=task_filter,
                        completion_filter=completion_filter,
                        reviewed_case_ids=set(decisions),
                        offset=offset,
                        limit=limit,
                    )
                except Exception as exc:  # pragma: no cover - HTTP boundary
                    _json_response(self, HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                _json_response(self, HTTPStatus.OK, page)
                return
            if parsed.path == "/api/case":
                query = parse_qs(parsed.query)
                case_id = string_value((query.get("case_id") or [""])[0])
                try:
                    case = queue_index.case_by_id(case_id)
                    if case is None:
                        raise ValueError(f"unknown case_id: {case_id!r}")
                except Exception as exc:  # pragma: no cover - HTTP boundary
                    _json_response(self, HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                _json_response(self, HTTPStatus.OK, {"case": case})
                return
            _json_response(self, HTTPStatus.NOT_FOUND, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802 - stdlib hook
            parsed = urlparse(self.path)
            if parsed.path == "/api/transcribe-note":
                try:
                    length = int(self.headers.get("Content-Length", "0") or 0)
                    if length <= 0:
                        raise ValueError("empty audio upload")
                    if length > MAX_TRANSCRIPTION_AUDIO_BYTES:
                        raise ValueError("audio upload is too large")
                    audio, filename, content_type = _extract_audio_upload(
                        self.rfile.read(length),
                        self.headers.get("Content-Type", ""),
                    )
                except ValueError as exc:  # pragma: no cover - HTTP boundary
                    _json_response(self, HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                try:
                    text = transcribe_note_audio(audio, filename=filename, content_type=content_type)
                except Exception as exc:  # pragma: no cover - HTTP boundary
                    _json_response(self, HTTPStatus.BAD_GATEWAY, {"error": str(exc)})
                    return
                _json_response(self, HTTPStatus.OK, {"text": text})
                return
            if parsed.path != "/api/decision":
                _json_response(self, HTTPStatus.NOT_FOUND, {"error": "not found"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0") or 0)
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("request body must be a JSON object")
                case = queue_index.case_by_id(string_value(payload.get("case_id")))
                if case is None:
                    raise ValueError(f"unknown case_id: {payload.get('case_id')!r}")
                record = review_decision_record(
                    case,
                    decision=string_value(payload.get("decision")),
                    selected_proposal_id=string_value(payload.get("selected_proposal_id")),
                    reviewer=string_value(payload.get("reviewer")),
                    note=string_value(payload.get("note")),
                    documents_have_identical_emails=bool(payload.get("documents_have_identical_emails")),
                    recommend_reocr=bool(payload.get("recommend_reocr")),
                )
                append_review_decision(decisions_file, record)
            except Exception as exc:  # pragma: no cover - HTTP boundary
                _json_response(self, HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                return
            _json_response(self, HTTPStatus.OK, {"record": record})

    return ReviewHandler


def run_review_server(
    queue_path: str | Path,
    *,
    decisions_path: str | Path = DEFAULT_REVIEW_DECISIONS_PATH,
    host: str = "127.0.0.1",
    port: int = 8765,
) -> None:
    handler = make_review_handler(queue_path, decisions_path)
    server = ThreadingHTTPServer((host, int(port)), handler)
    print(f"review_url: http://{host}:{int(port)}/")
    print(f"review_queue_jsonl: {Path(queue_path).expanduser().resolve()}")
    print(f"review_decisions_jsonl: {Path(decisions_path).expanduser().resolve()}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:  # pragma: no cover - interactive path
        pass
    finally:
        server.server_close()


__all__ = [
    "ReviewQueueIndex",
    "make_review_handler",
    "run_review_server",
    "transcribe_note_audio",
]
