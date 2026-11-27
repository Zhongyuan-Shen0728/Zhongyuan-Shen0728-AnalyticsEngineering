"""Checks for the silver layer: reconciles with bronze, keys and values valid, business rules hold."""
import duckdb
import pytest

from src.bronze import load_bronze
from src.config import EXPECTED_COLUMNS, MAPPINGS, RAW_DIR, RULES, SOURCES, TABLES
from src.silver import build_silver

BRONZE, SILVER = TABLES["bronze"], TABLES["silver"]


def build(con):
    """Load bronze and build silver in the given connection; return the reconciliation counts."""
    load_bronze(con, RAW_DIR, SOURCES, BRONZE)
    return build_silver(con, BRONZE, SILVER, EXPECTED_COLUMNS, RULES, MAPPINGS)


@pytest.fixture(scope="module")
def db():
    """Built once for this file in memory; tests that change data use their own connection."""
    con = duckdb.connect()
    stats = build(con)
    yield con, stats
    con.close()


def one(con, sql, params=None):
    """Return the single value of a query."""
    return con.execute(sql, params or []).fetchall()[0][0]


# ---------- reconciliation with bronze ----------

@pytest.mark.parametrize("name", list(SOURCES))
def test_silver_rows_equal_bronze_minus_removed(db, name):
    _, stats = db
    s = stats[SILVER[name]]
    assert s["silver_rows"] == s["bronze_rows"] - s["exact_duplicates_removed"] - s["near_duplicates_merged"]


def test_one_member_row_per_member_id_in_bronze(db):
    con, _ = db
    assert one(con, f"SELECT count(*) FROM {SILVER['members']}") == \
           one(con, f"SELECT count(DISTINCT upper(trim(member_id))) FROM {BRONZE['members']}")


def test_no_loan_dropped_except_exact_duplicates(db):
    """Orphans and date problems are flagged, not deleted."""
    con, _ = db
    assert one(con, f"SELECT count(*) FROM {SILVER['loans']}") == \
           one(con, f"SELECT count(*) FROM (SELECT DISTINCT * EXCLUDE (_source_file, _loaded_at) FROM {BRONZE['loans']})")


# ---------- keys ----------

@pytest.mark.parametrize("name, key", [("branches", "branch_id"), ("members", "member_id"),
                                       ("items", "item_id"), ("loans", "loan_id")])
def test_primary_key_unique_and_not_null(db, name, key):
    con, _ = db
    table = SILVER[name]
    assert one(con, f"SELECT count(*) - count(DISTINCT {key}) FROM {table}") == 0
    assert one(con, f"SELECT count(*) FROM {table} WHERE {key} IS NULL") == 0


@pytest.mark.parametrize("name", ["members", "items", "loans"])
def test_branch_ids_exist_in_branches(db, name):
    con, _ = db
    col = "branch_id" if name == "loans" else "home_branch_id"
    assert one(con, f"SELECT count(*) FROM {SILVER[name]} "
                    f"WHERE {col} NOT IN (SELECT branch_id FROM {SILVER['branches']})") == 0


def test_match_flags_agree_with_dimension_tables(db):
    con, _ = db
    L, M, I = SILVER["loans"], SILVER["members"], SILVER["items"]
    assert one(con, f"SELECT count(*) FROM {L} WHERE member_matched <> (member_id IN (SELECT member_id FROM {M}))") == 0
    assert one(con, f"SELECT count(*) FROM {L} WHERE item_matched <> (item_id IN (SELECT item_id FROM {I}))") == 0


# ---------- standard values ----------

@pytest.mark.parametrize("table, column, allowed", [
    ("members", "age_band", sorted(set(MAPPINGS["age_band"].values()))),
    ("members", "membership_type", RULES["membership_types"]),
    ("items", "category", sorted(set(MAPPINGS["category"].values()))),
    ("items", "item_type", list(RULES["item_types"])),
    ("loans", "loan_status", ["open", "returned", "returned_date_invalid"]),
])
def test_only_standard_values(db, table, column, allowed):
    con, _ = db
    values = {r[0] for r in con.execute(f"SELECT DISTINCT {column} FROM {SILVER[table]}").fetchall()}
    assert values <= set(allowed), values - set(allowed)
    assert None not in values


def test_postcodes_upper_case_with_one_space(db):
    con, _ = db
    assert one(con, f"SELECT count(*) FROM {SILVER['members']} WHERE postcode IS NOT NULL AND NOT "
                    r"regexp_matches(postcode, '^[A-Z]{1,2}[0-9][A-Z0-9]? [0-9][A-Z]{2}$')") == 0


def test_replacement_cost_positive(db):
    con, _ = db
    assert one(con, f"SELECT count(*) FROM {SILVER['items']} WHERE replacement_cost <= 0") == 0


# ---------- dates ----------

def test_all_required_dates_parsed(db):
    con, _ = db
    assert one(con, f"SELECT count(*) FROM {SILVER['members']} WHERE join_date IS NULL") == 0
    assert one(con, f"SELECT count(*) FROM {SILVER['loans']} WHERE loan_date IS NULL OR due_date IS NULL") == 0


def test_loans_inside_coverage_year(db):
    con, _ = db
    year = RULES["as_of_date"].year
    assert one(con, f"SELECT count(*) FROM {SILVER['loans']} WHERE year(loan_date) <> ?", [year]) == 0


def test_due_date_follows_loan_period(db):
    con, _ = db
    cases = " ".join(f"WHEN '{t}' THEN {r['loan_days']}" for t, r in RULES["item_types"].items())
    assert one(con, f"""SELECT count(*) FROM {SILVER['loans']} l JOIN {SILVER['items']} i USING (item_id)
                        WHERE l.due_date - l.loan_date <> CASE i.item_type {cases} END""") == 0


def test_no_return_before_loan_left(db):
    con, _ = db
    assert one(con, f"SELECT count(*) FROM {SILVER['loans']} WHERE return_date < loan_date") == 0


def test_status_matches_return_date(db):
    con, _ = db
    L = SILVER["loans"]
    assert one(con, f"SELECT count(*) FROM {L} WHERE (loan_status = 'returned') <> (return_date IS NOT NULL)") == 0
    assert one(con, f"SELECT count(*) FROM {L} WHERE (loan_status = 'returned_date_invalid') <> return_before_loan") == 0


# ---------- fines ----------

def test_fines_within_zero_and_cap(db):
    con, _ = db
    assert one(con, f"SELECT count(*) FROM {SILVER['loans']} WHERE fine_charged < 0 OR fine_charged > ?",
               [RULES["fine_cap"]]) == 0


def test_fine_present_exactly_when_item_came_back(db):
    """Open loans have no fine yet; every loan with a return record has one (blank was zero)."""
    con, _ = db
    assert one(con, f"SELECT count(*) FROM {SILVER['loans']} WHERE (fine_charged IS NULL) <> (loan_status = 'open')") == 0


def test_fine_equals_rule_for_valid_returns(db):
    """After the stated fixes, every valid return of a known item is charged exactly what the rules give."""
    con, _ = db
    assert one(con, f"SELECT count(*) FROM {SILVER['loans']} WHERE expected_fine IS NOT NULL "
                    "AND fine_charged <> expected_fine") == 0


def test_no_fine_on_fine_free_categories(db):
    con, _ = db
    assert one(con, f"""SELECT count(*) FROM {SILVER['loans']} l JOIN {SILVER['items']} i USING (item_id)
                        WHERE list_contains(?, i.category) AND l.fine_charged > 0""",
               [RULES["fine_free_categories"]]) == 0


# ---------- the pipeline stops on bad input ----------

def test_rerun_gives_same_result(db):
    con, _ = db
    snap = lambda: {t: con.execute(f"SELECT * FROM {t} ORDER BY ALL").fetchall() for t in SILVER.values()}
    first = snap()
    build_silver(con, BRONZE, SILVER, EXPECTED_COLUMNS, RULES, MAPPINGS)
    assert snap() == first


def test_renamed_column_stops_silver():
    with duckdb.connect() as con:
        load_bronze(con, RAW_DIR, SOURCES, BRONZE)
        con.execute(f"ALTER TABLE {BRONZE['items']} RENAME COLUMN category TO genre")
        with pytest.raises(ValueError, match="Unexpected columns"):
            build_silver(con, BRONZE, SILVER, EXPECTED_COLUMNS, RULES, MAPPINGS)


def test_unknown_category_spelling_stops_silver_and_keeps_old_tables():
    with duckdb.connect() as con:
        build(con)
        before = one(con, f"SELECT count(*) FROM {SILVER['items']}")
        con.execute(f"UPDATE {BRONZE['items']} SET category = 'Poetry' WHERE item_id = 'I0001'")
        with pytest.raises(ValueError, match="category spelling"):
            build_silver(con, BRONZE, SILVER, EXPECTED_COLUMNS, RULES, MAPPINGS)
        assert one(con, f"SELECT count(*) FROM {SILVER['items']} WHERE category = 'Poetry'") == 0
        assert one(con, f"SELECT count(*) FROM {SILVER['items']}") == before


def test_conflicting_member_rows_stop_silver():
    """Two rows for one member that still disagree after cleaning cannot be merged safely."""
    with duckdb.connect() as con:
        load_bronze(con, RAW_DIR, SOURCES, BRONZE)
        con.execute(f"""INSERT INTO {BRONZE['members']}
                        SELECT * REPLACE ('Concession' AS membership_type)
                        FROM {BRONZE['members']} WHERE member_id = 'M00001' AND membership_type <> 'Concession'""")
        with pytest.raises(ValueError, match="member_id still repeated"):
            build_silver(con, BRONZE, SILVER, EXPECTED_COLUMNS, RULES, MAPPINGS)
