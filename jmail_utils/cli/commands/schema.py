"""Schema-inspection CLI command.

This module owns the ``jmail schema`` handler. It consumes a parquet-backed
corpus path and prints the detected DuckDB/Arrow schema plus missing-column
warnings. It does not build maps, query messages, or mutate artifacts.
"""

from __future__ import annotations

import argparse

from jmail_utils.cli.commands.common import _load_corpus_connection


def _cmd_schema(args: argparse.Namespace) -> int:
    connection = _load_corpus_connection(args)
    try:
        print(f"parquet: {connection.parquet_path}")
        if connection.schema.missing_required:
            print(f"missing_required: {', '.join(connection.schema.missing_required)}")
        if connection.schema.missing_optional:
            print(f"missing_optional: {', '.join(connection.schema.missing_optional)}")
        for name, type_name in ((column["name"], column["type"]) for column in connection.schema.columns):
            print(f"- {name}: {type_name}")
        return 0
    finally:
        connection.close()
