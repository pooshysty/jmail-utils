"""DuckDB connection and parquet relation setup for corpus access."""

from __future__ import annotations

import logging
from pathlib import Path

import duckdb

from jmail_utils.core.artifacts import DEFAULT_PARQUET
from jmail_utils.corpus.schema import _EXPECTED_OPTIONAL_COLUMNS, _REQUIRED_COLUMNS, CorpusSchema, SchemaValidationError

logger = logging.getLogger(__name__)

BROKEN_YEAR_MIN = 1900
BROKEN_YEAR_MAX = 2100


class CorpusConnection:
    """Own DuckDB connection lifecycle, schema validation, and SQL snippets."""

    def __init__(self, parquet_path: str | Path, *, database_path: str | Path | None = None) -> None:
        self.parquet_path = Path(parquet_path).expanduser().resolve()
        if not self.parquet_path.exists():
            if self.parquet_path == DEFAULT_PARQUET.expanduser().resolve():
                raise FileNotFoundError(
                    f"Parquet file not found at default path: {self.parquet_path}. "
                    f"Put your local corpus at {DEFAULT_PARQUET} or pass --file PATH."
                )
            raise FileNotFoundError(f"Parquet file not found: {self.parquet_path}")

        self.database_path = Path(database_path).expanduser().resolve() if database_path is not None else None
        if self.database_path is not None:
            self.database_path.parent.mkdir(parents=True, exist_ok=True)
            self.connection = duckdb.connect(self.database_path.as_posix())
            logger.debug("Opened DuckDB database at %s", self.database_path)
        else:
            self.connection = duckdb.connect()
            logger.debug("Opened in-memory DuckDB connection for %s", self.parquet_path)

        self.run_best_effort("PRAGMA disable_progress_bar", label="disable progress bar")
        self.parquet_sql = f"read_parquet('{self.parquet_path.as_posix()}')"
        self.relation_sql = self.parquet_sql
        self.schema = self._inspect_schema()
        self._assert_compatible_schema()
        self.available_columns = set(self.schema.available_names)
        if self.database_path is not None:
            self._materialize_parquet_table()
            self.relation_sql = "corpus_rows"

    def run_best_effort(self, sql: str, *, label: str) -> None:
        try:
            self.connection.execute(sql)
        except Exception as exc:
            logger.warning("Optional DuckDB step failed (%s): %s", label, exc)

    def close(self) -> None:
        try:
            self.connection.close()
        except Exception as exc:
            logger.debug("DuckDB close raised %s", exc)

    def _inspect_schema(self) -> CorpusSchema:
        rows = self.connection.execute(f"DESCRIBE SELECT * FROM {self.parquet_sql}").fetchall()
        columns = tuple({"name": str(name), "type": str(type_name)} for name, type_name, *_ in rows)
        names = {column["name"] for column in columns}
        missing_required = tuple(name for name in _REQUIRED_COLUMNS if name not in names)
        missing_optional = tuple(name for name in _EXPECTED_OPTIONAL_COLUMNS if name not in names)
        known = set(_REQUIRED_COLUMNS) | set(_EXPECTED_OPTIONAL_COLUMNS)
        unexpected = tuple(sorted(name for name in names if name not in known))
        if missing_optional:
            logger.info("Optional parquet columns missing: %s", ", ".join(missing_optional))
        if unexpected:
            logger.info("Unexpected parquet columns present: %s", ", ".join(unexpected))
        return CorpusSchema(
            columns=columns,
            missing_required=missing_required,
            missing_optional=missing_optional,
            unexpected=unexpected,
        )

    def _assert_compatible_schema(self) -> None:
        if self.schema.is_compatible:
            return
        missing = ", ".join(self.schema.missing_required)
        raise SchemaValidationError(
            f"Parquet schema is missing required columns: {missing}. Available columns: {', '.join(self.schema.available_names)}"
        )

    def _materialize_parquet_table(self) -> None:
        exists = self.connection.execute(
            "SELECT 1 FROM information_schema.tables WHERE table_name = 'corpus_rows' LIMIT 1"
        ).fetchone()
        if exists:
            logger.debug("Using existing materialized corpus_rows table in %s", self.database_path)
            return
        logger.info("Materializing parquet corpus into DuckDB table corpus_rows")
        self.connection.execute(f"CREATE TABLE corpus_rows AS SELECT * FROM {self.parquet_sql}")
        self.run_best_effort(
            "CREATE INDEX corpus_rows_doc_id_idx ON corpus_rows(doc_id)",
            label="create corpus_rows doc_id index",
        )
        self.run_best_effort("ANALYZE corpus_rows", label="analyze corpus_rows")

    def has_column(self, column: str) -> bool:
        return column in self.available_columns

    def sql_value(self, column: str) -> str:
        if column not in self.available_columns:
            return "''"
        return f"coalesce(cast({column} AS VARCHAR), '')"

    def body_expression(self) -> str:
        """Return the parity-preserving body expression used by the corpus readers."""

        if "content_markdown" in self.available_columns and "content_html" in self.available_columns:
            return "coalesce(cast(content_markdown AS VARCHAR), cast(content_html AS VARCHAR), '')"
        if "content_markdown" in self.available_columns:
            return self.sql_value("content_markdown")
        if "content_html" in self.available_columns:
            return self.sql_value("content_html")
        return "''"

    def sent_ts_expression(self) -> str:
        return "try_cast(sent_at AS TIMESTAMP)"

    def sent_year_expression(self) -> str:
        return "try_cast(substr(cast(sent_at AS VARCHAR), 1, 4) AS INTEGER)"

    def broken_date_expression(self) -> str:
        year_sql = self.sent_year_expression()
        return f"({year_sql} IS NOT NULL AND ({year_sql} < {BROKEN_YEAR_MIN} OR {year_sql} > {BROKEN_YEAR_MAX}))"


__all__ = ["BROKEN_YEAR_MAX", "BROKEN_YEAR_MIN", "CorpusConnection"]
