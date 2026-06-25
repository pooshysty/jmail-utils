#!/usr/bin/env python3
"""Generate docs/cli.md from the argparse parser.

The parser is the source of truth. Run this script from the repo root and
redirect stdout to docs/cli.md, or pass --out to write the file directly.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterable
from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from jmail_utils.cli.parser import build_parser


def _subparser_actions(parser: argparse.ArgumentParser) -> Iterable[argparse._SubParsersAction]:
    for action in parser._actions:
        if isinstance(action, argparse._SubParsersAction):
            yield action


def _iter_command_parsers(
    parser: argparse.ArgumentParser,
    command_words: tuple[str, ...] = (),
) -> Iterable[tuple[tuple[str, ...], argparse.ArgumentParser]]:
    yield command_words, parser
    for subparser_action in _subparser_actions(parser):
        for name, child in sorted(subparser_action.choices.items()):
            yield from _iter_command_parsers(child, (*command_words, name))


def _heading_for(command_words: tuple[str, ...]) -> str:
    command = "jmail" if not command_words else "jmail " + " ".join(command_words)
    level = min(2 + len(command_words), 6)
    return f"{'#' * level} `{command}`"


def generate_markdown() -> str:
    parser = build_parser()
    lines: list[str] = [
        "# CLI reference",
        "",
        "Generated from `jmail_utils.cli.parser.build_parser()`.",
        "",
    ]
    for command_words, command_parser in _iter_command_parsers(parser):
        lines.append(_heading_for(command_words))
        lines.append("")
        help_text = command_parser.format_help().rstrip()
        lines.append("```text")
        lines.append(help_text)
        lines.append("```")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    arg_parser = argparse.ArgumentParser(description="Generate docs/cli.md from argparse")
    arg_parser.add_argument("--out", default=None, help="Optional output path; defaults to stdout")
    args = arg_parser.parse_args(argv)
    content = generate_markdown()
    if args.out:
        output = Path(args.out).expanduser().resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(content, encoding="utf-8")
    else:
        sys.stdout.write(content)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
