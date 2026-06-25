"""Read-only placeholder UI for participant entity review."""

from __future__ import annotations

from collections import Counter
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from typing import Any, Iterable, Mapping
from urllib.parse import urlparse

from jmail_utils.core.artifacts import (
    DEFAULT_ENTITY_OVERRIDES_DIR,
    DEFAULT_MAPS_DIR,
    ENTITY_GROUP_ANCHOR_QUEUE_BASENAME,
    ENTITY_GROUP_REVIEW_QUEUE_BASENAME,
    string_value,
)
from jmail_utils.review.data.overrides import (
    ENTITY_GROUP_LINKS_JSONL_FILENAME,
    ENTITY_NAMES_JSONL_FILENAME,
    SUSPICIOUS_EMAIL_TERMS_JSONL_FILENAME,
    load_override_records,
)


def _load_jsonl(path: Path, *, limit: int = 5) -> tuple[int, list[dict[str, object]]]:
    if not path.exists():
        return 0, []
    total = 0
    sample: list[dict[str, object]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            text = line.strip()
            if not text:
                continue
            total += 1
            if len(sample) < limit:
                record = json.loads(text)
                if isinstance(record, dict):
                    sample.append(record)
    return total, sample


def _override_counts(overrides_dir: Path) -> dict[str, object]:
    files = {
        "entity_names": ENTITY_NAMES_JSONL_FILENAME,
        "entity_group_links": ENTITY_GROUP_LINKS_JSONL_FILENAME,
        "suspicious_email_terms": SUSPICIOUS_EMAIL_TERMS_JSONL_FILENAME,
    }
    counts: dict[str, object] = {}
    for key, filename in files.items():
        path = overrides_dir / filename
        if not path.exists():
            counts[key] = {"path": str(path), "total": 0, "record_types": {}}
            continue
        records = load_override_records(path)
        record_types = Counter(string_value(record.get("record_type")) for record in records)
        counts[key] = {
            "path": str(path),
            "total": len(records),
            "record_types": dict(sorted(record_types.items())),
        }
    return counts


def entity_review_state(
    *,
    maps_dir: str | Path = DEFAULT_MAPS_DIR,
    overrides_dir: str | Path = DEFAULT_ENTITY_OVERRIDES_DIR,
) -> dict[str, object]:
    maps_root = Path(maps_dir).expanduser().resolve()
    overrides_root = Path(overrides_dir).expanduser().resolve()
    anchor_path = maps_root / f"{ENTITY_GROUP_ANCHOR_QUEUE_BASENAME}.jsonl"
    variant_path = maps_root / f"{ENTITY_GROUP_REVIEW_QUEUE_BASENAME}.jsonl"
    anchor_count, anchor_sample = _load_jsonl(anchor_path)
    variant_count, variant_sample = _load_jsonl(variant_path)
    return {
        "maps_dir": str(maps_root),
        "overrides_dir": str(overrides_root),
        "queues": {
            "anchor": {"path": str(anchor_path), "total": anchor_count, "sample": anchor_sample},
            "variant": {"path": str(variant_path), "total": variant_count, "sample": variant_sample},
        },
        "overrides": _override_counts(overrides_root),
    }


def _escape(value: object) -> str:
    return (
        str(value if value is not None else "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _sample_rows(rows: Iterable[Mapping[str, object]]) -> str:
    cards: list[str] = []
    for row in rows:
        title = string_value(row.get("canonical_name")) or string_value(row.get("raw_contact")) or string_value(row.get("group_id"))
        subtitle = string_value(row.get("raw_contact")) or string_value(row.get("group_examples")) or string_value(row.get("canonical_email"))
        cards.append(
            f"""
            <div class="card">
              <div class="row">
                <strong>{_escape(title)}</strong>
                <span>{_escape(row.get("recommended_action"))}</span>
              </div>
              <div class="muted">{_escape(subtitle)}</div>
              <pre>{_escape(json.dumps(row, ensure_ascii=False, indent=2))}</pre>
            </div>
            """
        )
    return "\n".join(cards) if cards else '<div class="card muted">No sample rows found.</div>'


def entity_review_html(state: Mapping[str, object]) -> str:
    queues = state.get("queues") if isinstance(state.get("queues"), Mapping) else {}
    overrides = state.get("overrides") if isinstance(state.get("overrides"), Mapping) else {}
    anchor = queues.get("anchor", {}) if isinstance(queues, Mapping) else {}
    variant = queues.get("variant", {}) if isinstance(queues, Mapping) else {}
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Entity Review Placeholder</title>
  <style>
    body {{ margin: 0; font: 14px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; color: #172033; background: #f4f6f8; }}
    main {{ max-width: 1120px; margin: 0 auto; padding: 24px; }}
    h1 {{ margin: 0 0 6px; font-size: 22px; }}
    h2 {{ margin: 22px 0 8px; font-size: 16px; }}
    .muted {{ color: #637083; }}
    .grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 12px; }}
    .card {{ background: white; border: 1px solid #d8e0ea; border-radius: 8px; padding: 12px; min-width: 0; }}
    .row {{ display: flex; gap: 10px; align-items: center; justify-content: space-between; }}
    .pill {{ display: inline-block; border: 1px solid #c9d5e2; border-radius: 999px; padding: 2px 8px; background: #fff; font-size: 12px; }}
    pre {{ white-space: pre-wrap; overflow-wrap: anywhere; max-height: 220px; overflow: auto; background: #f7f9fb; border: 1px solid #d8e0ea; border-radius: 6px; padding: 8px; }}
    code {{ background: #eef2f6; border-radius: 4px; padding: 1px 4px; }}
  </style>
</head>
<body>
  <main>
    <h1>Entity Review</h1>
    <p class="muted">Read-only placeholder for participant entity review. The old manual UI was removed; this page keeps the workflow visible until a real reviewer surface is rebuilt.</p>
    <div class="grid">
      <div class="card">
        <strong>Generated maps</strong>
        <p class="muted">Root <code>{_escape(state.get("maps_dir"))}</code></p>
        <p><span class="pill">{_escape(anchor.get("total", 0))} anchor cases</span> <span class="pill">{_escape(variant.get("total", 0))} variant cases</span></p>
      </div>
      <div class="card">
        <strong>Manual overrides</strong>
        <p class="muted">Root <code>{_escape(state.get("overrides_dir"))}</code></p>
        <pre>{_escape(json.dumps(overrides, ensure_ascii=False, indent=2))}</pre>
      </div>
      <div class="card">
        <strong>TODO</strong>
        <p>Rebuild this as a write-capable UI when we need more entity labels.</p>
        <p class="muted">It should save anchor, alias, and group-link decisions back to <code>review/overrides/</code>, then run map rebuild and parity checks.</p>
      </div>
    </div>
    <h2>Anchor Queue Sample</h2>
    {_sample_rows(anchor.get("sample", ()) if isinstance(anchor, Mapping) else ())}
    <h2>Variant Queue Sample</h2>
    {_sample_rows(variant.get("sample", ()) if isinstance(variant, Mapping) else ())}
  </main>
</body>
</html>"""


def _json_response(handler: BaseHTTPRequestHandler, payload: Mapping[str, object]) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(HTTPStatus.OK)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _html_response(handler: BaseHTTPRequestHandler, html: str) -> None:
    body = html.encode("utf-8")
    handler.send_response(HTTPStatus.OK)
    handler.send_header("Content-Type", "text/html; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def make_entity_review_handler(
    *,
    maps_dir: str | Path = DEFAULT_MAPS_DIR,
    overrides_dir: str | Path = DEFAULT_ENTITY_OVERRIDES_DIR,
):
    state = entity_review_state(maps_dir=maps_dir, overrides_dir=overrides_dir)

    class EntityReviewHandler(BaseHTTPRequestHandler):
        server_version = "JmailEntityReview/1"

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002 - stdlib signature
            return

        def do_GET(self) -> None:  # noqa: N802 - stdlib hook
            parsed = urlparse(self.path)
            if parsed.path == "/":
                _html_response(self, entity_review_html(state))
                return
            if parsed.path == "/api/state":
                _json_response(self, state)
                return
            self.send_error(HTTPStatus.NOT_FOUND, "not found")

    return EntityReviewHandler


def run_entity_review_server(
    *,
    maps_dir: str | Path = DEFAULT_MAPS_DIR,
    overrides_dir: str | Path = DEFAULT_ENTITY_OVERRIDES_DIR,
    host: str = "127.0.0.1",
    port: int = 8766,
) -> None:
    handler = make_entity_review_handler(maps_dir=maps_dir, overrides_dir=overrides_dir)
    server = ThreadingHTTPServer((host, int(port)), handler)
    print(f"entity_review_url: http://{host}:{int(port)}/")
    print(f"entity_maps_dir: {Path(maps_dir).expanduser().resolve()}")
    print(f"entity_overrides_dir: {Path(overrides_dir).expanduser().resolve()}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:  # pragma: no cover - interactive path
        pass
    finally:
        server.server_close()


__all__ = [
    "entity_review_html",
    "entity_review_state",
    "make_entity_review_handler",
    "run_entity_review_server",
]

