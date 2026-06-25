"""Top-level CLI execution wrapper.

This module owns parser construction, logging setup, default map path adjustment, and exception-to-exit-code handling. It consumes argv and command callbacks registered by the parser. It does not implement individual command families."""

from __future__ import annotations

import sys

from jmail_utils.corpus.schema import SchemaValidationError
from jmail_utils.cli.commands import (
    DEFAULT_LINKED_DOCUMENT_CLUSTERS,
    configure_logging,
    logger,
    _maps_dir_path,
)
from jmail_utils.cli.parser import build_parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    configure_logging(args.log_level)
    if getattr(args, "command", None) == "build" and getattr(args, "build_command", None) == "maps":
        maps_dir = _maps_dir_path(args)
        if str(args.linked_document_clusters) == str(DEFAULT_LINKED_DOCUMENT_CLUSTERS):
            args.linked_document_clusters = str(maps_dir / DEFAULT_LINKED_DOCUMENT_CLUSTERS.name)
    try:
        return int(args.func(args))
    except (FileNotFoundError, RuntimeError, SchemaValidationError, ValueError) as exc:
        logger.error("%s", exc)
        print(str(exc), file=sys.stderr)
        return 1

if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
