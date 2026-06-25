"""Module entry point for python -m jmail_utils.cli.

This file delegates directly to the CLI main function and exists only to expose package execution. It consumes process argv and returns the CLI exit code. It does not own parser or command behavior."""

from __future__ import annotations

from jmail_utils.cli.main import main

if __name__ == "__main__":
    raise SystemExit(main())
