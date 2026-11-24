"""Checks for the bronze layer: nothing lost, nothing changed, metadata recorded, safe to re-run."""
import csv
from datetime import datetime

import duckdb
import pytest

from src.bronze import load_bronze
from src.config import RAW_DIR, SOURCES, TABLES

BRONZE = TABLES["bronze"]
METADATA = ["_source_file", "_loaded_at"]


def read_raw(file_name: str) -> tuple[list[str], list[list[str]]]:
    """Read a raw file with Python's csv module, independently of DuckDB."""
    with open(RAW_DIR / file_name, newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    return rows[0], rows[1:]  # header, data rows


@pytest.fixture
def con():
    """A fresh in-memory database with bronze loaded, so tests never touch the real file."""
    conn = duckdb.connect()
    load_bronze(conn, RAW_DIR, SOURCES, BRONZE)
    yield conn
    conn.close()


def test_load_bronze_returns_expected_counts():
    """The row-count dictionary returned by load_bronze matches every raw file."""
    with duckdb.connect() as conn:
        counts = load_bronze(conn, RAW_DIR, SOURCES, BRONZE)
    expected = {BRONZE[name]: len(read_raw(file_name)[1]) for name, file_name in SOURCES.items()}
    assert counts == expected


@pytest.mark.parametrize("name", list(SOURCES))
def test_row_count_matches_raw_file(con, name):
    _, rows = read_raw(SOURCES[name])
    n = con.execute(f"SELECT count(*) FROM {BRONZE[name]}").fetchall()[0][0]
    assert n == len(rows)


@pytest.mark.parametrize("name", list(SOURCES))
def test_columns_match_raw_header_plus_metadata(con, name):
    header, _ = read_raw(SOURCES[name])
    cols = [r[0] for r in con.execute(f"DESCRIBE {BRONZE[name]}").fetchall()]
    assert cols == header + METADATA


@pytest.mark.parametrize("name", list(SOURCES))
def test_column_types_are_text_plus_typed_metadata(con, name):
    """Raw columns stay VARCHAR so nothing is parsed early; metadata columns have fixed types."""
    col_types = {r[0]: r[1] for r in con.execute(f"DESCRIBE {BRONZE[name]}").fetchall()}
    raw_types = {col: dtype for col, dtype in col_types.items() if col not in METADATA}
    assert set(raw_types.values()) == {"VARCHAR"}
    assert col_types["_source_file"] == "VARCHAR"
    assert col_types["_loaded_at"] == "TIMESTAMP"


@pytest.mark.parametrize("name", list(SOURCES))
def test_values_unchanged(con, name):
    """Every value is identical to the raw file, spaces and '£' included (blank cells become NULL)."""
    header, rows = read_raw(SOURCES[name])
    expected = sorted(tuple(r) for r in rows)
    cols = ", ".join(f'coalesce("{c}", \'\')' for c in header)
    actual = sorted(con.execute(f"SELECT {cols} FROM {BRONZE[name]}").fetchall())
    assert actual == expected


@pytest.mark.parametrize("name", list(SOURCES))
def test_metadata_values_are_populated(con, name):
    """Every row records its exact source filename and a non-null UTC load timestamp."""
    table = BRONZE[name]
    source_vals = con.execute(f"SELECT DISTINCT _source_file FROM {table}").fetchall()
    null_ts = con.execute(f"SELECT count(*) FROM {table} WHERE _loaded_at IS NULL").fetchall()[0][0]
    assert source_vals == [(SOURCES[name],)]
    assert null_ts == 0


def test_single_run_shares_one_batch_timestamp(con):
    """All bronze tables loaded in one run receive the exact same _loaded_at timestamp."""
    stamps = {
        row[0]
        for name in SOURCES
        for row in con.execute(f"SELECT DISTINCT _loaded_at FROM {BRONZE[name]}").fetchall()
    }
    assert len(stamps) == 1
    assert isinstance(next(iter(stamps)), datetime)


def test_rerun_gives_same_result(con):
    """Idempotent: re-running neither duplicates rows nor leaves stale tables behind."""
    def snapshot():
        return {
            name: con.execute(
                f"SELECT * EXCLUDE (_loaded_at) FROM {BRONZE[name]} ORDER BY ALL"
            ).fetchall()
            for name in SOURCES
        }

    first = snapshot()

    # Re-run on populated tables: must replace rather than append duplicate rows
    load_bronze(con, RAW_DIR, SOURCES, BRONZE)
    assert snapshot() == first

    # Corrupt a table and re-run: must rebuild cleanly from raw files
    con.execute(f"DELETE FROM {BRONZE['branches']}")
    load_bronze(con, RAW_DIR, SOURCES, BRONZE)
    assert snapshot() == first


def test_missing_file_stops_load_before_creating_tables(tmp_path):
    """If any expected file is missing, load_bronze fails upfront without partially loading tables."""
    (tmp_path / "branches.csv").write_text("branch_id,branch_name\nB01,Central\n", encoding="utf-8")
    partial_sources = {"branches": "branches.csv", "members": "members.csv"}
    partial_tables = {"branches": "bronze_branches", "members": "bronze_members"}

    with duckdb.connect() as conn:
        with pytest.raises(FileNotFoundError, match="members.csv"):
            load_bronze(conn, tmp_path, partial_sources, partial_tables)
        created = conn.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'main'"
        ).fetchall()
        assert created == []


def test_corrupt_file_leaves_existing_tables_untouched(tmp_path):
    """A file that cannot be parsed rolls back the whole load, so no table is half new, half old."""
    (tmp_path / "branches.csv").write_text("branch_id,branch_name\nB01,Central\n", encoding="utf-8")
    (tmp_path / "members.csv").write_text('member_id,x\nM1,"broken\nM2,ok,extra,cols\n', encoding="utf-8")
    sources = {"branches": "branches.csv", "members": "members.csv"}
    tables = {"branches": "bronze_branches", "members": "bronze_members"}

    with duckdb.connect() as conn:
        conn.execute("CREATE TABLE bronze_branches AS SELECT 'OLD' AS branch_id")
        with pytest.raises(duckdb.Error):
            load_bronze(conn, tmp_path, sources, tables)
        assert conn.execute("SELECT * FROM bronze_branches").fetchall() == [("OLD",)]
