"""Bronze layer: load each raw CSV into DuckDB exactly as it is, as text, plus load metadata."""
from datetime import datetime, timezone
from pathlib import Path

import duckdb


def check_sources(raw_dir: Path, sources: dict) -> None:
    """Stop before loading anything if an expected raw file is missing."""
    missing = [f for f in sources.values() if not (raw_dir / f).is_file()]
    if missing:
        raise FileNotFoundError(f"Missing raw files in {raw_dir}: {missing}")


def load_bronze(con: duckdb.DuckDBPyConnection, raw_dir: Path, sources: dict, tables: dict) -> dict:
    """Load every source file into its bronze table and return the row count of each table.

    All columns are read as text (all_varchar) so nothing is converted or cleaned here:
    leading spaces, '£' signs and mixed date formats stay as they are for silver to handle.
    CREATE OR REPLACE means running this twice gives the same tables (idempotent).
    The whole load runs in one transaction: if any file cannot be read, every table is
    left as it was, so bronze is never half new and half old.
    """
    check_sources(raw_dir, sources)
    loaded_at = datetime.now(timezone.utc).replace(tzinfo=None)  # stored as UTC
    counts = {}
    con.execute("BEGIN TRANSACTION")
    try:
        for name, file_name in sources.items():
            table = tables[name]
            con.execute(
                f"""
                CREATE OR REPLACE TABLE {table} AS
                SELECT *,
                       ? AS _source_file,
                       ?::TIMESTAMP AS _loaded_at
                FROM read_csv(?, header = true, delim = ',', quote = '"',
                              all_varchar = true, auto_detect = true)
                """,
                [file_name, loaded_at, str(raw_dir / file_name)],
            )
            counts[table] = con.execute(f"SELECT count(*) FROM {table}").fetchall()[0][0]
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    return counts
