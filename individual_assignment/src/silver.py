"""Silver layer: clean, standardise and de-duplicate the bronze tables.

Decisions (recorded in docs/test_log.md and the report):
- Exact duplicate rows are removed. Members are de-duplicated only after dates, postcodes
  and age bands are standardised, so near-duplicates collapse into one row.
- Nothing else is deleted. Problems are fixed by a stated rule or kept and flagged,
  so their effect on the figures can be measured.
- Business rules and spelling maps come from config/settings.yaml, not from this file.
"""
import duckdb

METADATA = ["_source_file", "_loaded_at"]


def check_columns(con: duckdb.DuckDBPyConnection, bronze: dict, expected: dict) -> None:
    """Stop if a bronze table does not have exactly the expected columns (e.g. a renamed column next month)."""
    problems = []
    for name, table in bronze.items():
        cols = [r[0] for r in con.execute(f"DESCRIBE {table}").fetchall() if r[0] not in METADATA]
        if cols != expected[name]:
            problems.append(f"{table}: expected {expected[name]}, got {cols}")
    if problems:
        raise ValueError("Unexpected columns in bronze:\n" + "\n".join(problems))


def _create_lookups(con: duckdb.DuckDBPyConnection, rules: dict, mappings: dict) -> None:
    """Turn the rules and spelling maps from settings.yaml into temporary tables and a date macro."""
    for name, mapping in mappings.items():
        con.execute(f"CREATE OR REPLACE TEMP TABLE map_{name} (raw VARCHAR, clean VARCHAR)")
        con.executemany(f"INSERT INTO map_{name} VALUES (?, ?)", list(mapping.items()))

    con.execute("CREATE OR REPLACE TEMP TABLE rule_item_type "
                "(item_type VARCHAR, loan_days INTEGER, fine_per_day DECIMAL(10, 2))")
    con.executemany("INSERT INTO rule_item_type VALUES (?, ?, ?)",
                    [(t, r["loan_days"], r["fine_per_day"]) for t, r in rules["item_types"].items()])

    # Try each listed format in turn; a value matching none of them becomes NULL and is caught below.
    attempts = ", ".join(f"try_strptime(trim(s), '{fmt}')" for fmt in rules["date_formats"])
    con.execute(f"CREATE OR REPLACE TEMP MACRO parse_date(s) AS CAST(coalesce({attempts}) AS DATE)")


def _stop_if_any(con: duckdb.DuckDBPyConnection, sql: str, message: str) -> None:
    """Run a query that counts bad rows and stop the pipeline if it finds any."""
    n = con.execute(sql).fetchall()[0][0]
    if n:
        raise ValueError(f"{message}: {n} rows")


def _build_branches(con, b, s):
    con.execute(f"""
        CREATE OR REPLACE TABLE {s} AS
        SELECT upper(trim(branch_id))          AS branch_id,
               trim(branch_name)               AS branch_name,
               trim(area)                      AS area,
               CAST(trim(opened_year) AS INTEGER) AS opened_year
        FROM {b}
    """)


def _build_members(con, b, s):
    con.execute(f"""
        CREATE OR REPLACE TABLE {s} AS
        SELECT DISTINCT                        -- de-duplicate AFTER standardising (832 -> 800)
               upper(trim(m.member_id))        AS member_id,
               parse_date(m.join_date)         AS join_date,
               a.clean                         AS age_band,
               trim(m.membership_type)         AS membership_type,
               upper(trim(m.home_branch_id))   AS home_branch_id,
               CASE WHEN nullif(trim(m.postcode), '') IS NULL THEN NULL
                    -- upper case, remove spaces, then put one space before the last 3 characters
                    ELSE regexp_replace(upper(replace(trim(m.postcode), ' ', '')), '^(.+)(.{{3}})$', '\\1 \\2')
               END                             AS postcode
        FROM {b} AS m
        LEFT JOIN map_age_band AS a ON lower(trim(m.age_band)) = a.raw
    """)
    _stop_if_any(con, f"SELECT count(*) FROM {b} WHERE parse_date(join_date) IS NULL",
                 "join_date in a format not listed in settings.yaml")
    _stop_if_any(con, f"SELECT count(*) FROM {b} WHERE age_band IS NOT NULL AND lower(trim(age_band)) "
                      "NOT IN (SELECT raw FROM map_age_band)", "age_band spelling not in settings.yaml")
    _stop_if_any(con, f"SELECT count(*) - count(DISTINCT member_id) FROM {s}",
                 "member_id still repeated after standardising (rows disagree, cannot choose one)")


def _build_items(con, b, s):
    con.execute(f"""
        CREATE OR REPLACE TABLE {s} AS
        SELECT upper(trim(i.item_id))          AS item_id,
               trim(i.title)                   AS title,
               trim(i.item_type)               AS item_type,
               c.clean                         AS category,
               CAST(nullif(replace(trim(i.replacement_cost), '£', ''), '') AS DECIMAL(10, 2))
                                               AS replacement_cost,
               upper(trim(i.home_branch_id))   AS home_branch_id
        FROM {b} AS i
        LEFT JOIN map_category AS c ON lower(trim(i.category)) = c.raw
    """)
    _stop_if_any(con, f"SELECT count(*) FROM {b} WHERE category IS NOT NULL AND lower(trim(category)) "
                      "NOT IN (SELECT raw FROM map_category)", "category spelling not in settings.yaml")
    _stop_if_any(con, f"SELECT count(*) FROM {s} WHERE item_type NOT IN (SELECT item_type FROM rule_item_type)",
                 "item_type with no loan rule in settings.yaml")


def _build_loans(con, b, s, members, items, rules):
    con.execute(f"""
        CREATE OR REPLACE TABLE {s} AS
        WITH raw AS (
            SELECT DISTINCT * EXCLUDE (_source_file, _loaded_at) FROM {b}      -- 6,060 -> 6,000
        ),
        typed AS (
            SELECT upper(trim(loan_id))   AS loan_id,
                   upper(trim(member_id)) AS member_id,
                   upper(trim(item_id))   AS item_id,
                   upper(trim(branch_id)) AS branch_id,
                   parse_date(loan_date)   AS loan_date,
                   parse_date(due_date)    AS due_date,
                   parse_date(return_date) AS recorded_return_date,
                   fine_charged            AS fine_charged_raw,
                   CAST(nullif(replace(trim(fine_charged), '£', ''), '') AS DECIMAL(10, 2)) AS fine_recorded
            FROM raw
        ),
        joined AS (
            SELECT t.*,
                   m.member_id IS NOT NULL AS member_matched,
                   i.item_id IS NOT NULL   AS item_matched,
                   m.join_date, i.item_type, i.category, r.fine_per_day
            FROM typed AS t
            LEFT JOIN {members} AS m ON m.member_id = t.member_id
            LEFT JOIN {items} AS i ON i.item_id = t.item_id
            LEFT JOIN rule_item_type AS r ON r.item_type = i.item_type
        ),
        flagged AS (
            SELECT *,
                   coalesce(recorded_return_date < loan_date, false) AS return_before_loan,
                   coalesce(loan_date < join_date, false)            AS is_pre_membership
            FROM joined
        ),
        cleaned AS (
            SELECT *,
                   -- an impossible return date is removed so no later figure can use it
                   CASE WHEN return_before_loan THEN NULL ELSE recorded_return_date END AS return_date,
                   CASE WHEN recorded_return_date IS NULL THEN 'open'
                        WHEN return_before_loan THEN 'returned_date_invalid'
                        ELSE 'returned' END AS loan_status,
                   CASE WHEN fine_recorded < 0 THEN 'negative_sign_removed'
                        WHEN fine_recorded > $fine_cap THEN 'divided_by_100'
                        WHEN fine_recorded IS NULL AND recorded_return_date IS NOT NULL THEN 'blank_set_to_zero'
                        ELSE 'none' END AS fine_fix,
                   CAST(CASE WHEN fine_recorded < 0 THEN -fine_recorded
                             WHEN fine_recorded > $fine_cap THEN fine_recorded / 100
                             WHEN fine_recorded IS NULL AND recorded_return_date IS NOT NULL THEN 0
                             ELSE fine_recorded END AS DECIMAL(10, 2)) AS fine_charged
            FROM flagged
        )
        SELECT loan_id, member_id, item_id, branch_id,
               loan_date, due_date, return_date, loan_status,
               CASE WHEN loan_status = 'returned' THEN greatest(return_date - due_date, 0) END AS days_late,
               loan_status = 'open' AND due_date <= $as_of_date AS overdue_at_as_of,
               fine_charged, fine_fix, fine_charged_raw,
               -- what the fine should be under the rules; only knowable for valid returns of known items
               CAST(CASE WHEN loan_status = 'returned' AND item_matched THEN
                        CASE WHEN list_contains($fine_free, category) THEN 0
                             ELSE least(CAST($fine_cap AS DECIMAL(10, 2)),
                                        greatest(return_date - due_date, 0) * fine_per_day)
                        END
                    END AS DECIMAL(10, 2)) AS expected_fine,
               member_matched, item_matched, return_before_loan, is_pre_membership
        FROM cleaned
    """, {"fine_cap": rules["fine_cap"], "as_of_date": rules["as_of_date"],
          "fine_free": rules["fine_free_categories"]})
    for col in ["loan_date", "due_date", "return_date"]:
        _stop_if_any(con, f"SELECT count(*) FROM {b} WHERE {col} IS NOT NULL AND parse_date({col}) IS NULL",
                     f"{col} in a format not listed in settings.yaml")
    _stop_if_any(con, f"SELECT count(*) - count(DISTINCT loan_id) FROM {s}",
                 "loan_id repeated after removing exact duplicates")


def build_silver(con: duckdb.DuckDBPyConnection, bronze: dict, silver: dict,
                 expected_columns: dict, rules: dict, mappings: dict) -> dict:
    """Build all silver tables in one transaction and return row counts for reconciliation."""
    check_columns(con, bronze, expected_columns)
    con.execute("BEGIN TRANSACTION")
    try:
        _create_lookups(con, rules, mappings)
        _build_branches(con, bronze["branches"], silver["branches"])
        _build_members(con, bronze["members"], silver["members"])
        _build_items(con, bronze["items"], silver["items"])
        _build_loans(con, bronze["loans"], silver["loans"], silver["members"], silver["items"], rules)
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise

    stats = {}
    for name in bronze:
        cols = ", ".join(f'"{c}"' for c in expected_columns[name])
        bronze_rows, distinct_rows = con.execute(
            f"SELECT count(*), (SELECT count(*) FROM (SELECT DISTINCT {cols} FROM {bronze[name]})) "
            f"FROM {bronze[name]}").fetchall()[0]
        silver_rows = con.execute(f"SELECT count(*) FROM {silver[name]}").fetchall()[0][0]
        stats[silver[name]] = {
            "bronze_rows": bronze_rows,
            "exact_duplicates_removed": bronze_rows - distinct_rows,
            "near_duplicates_merged": distinct_rows - silver_rows,
            "silver_rows": silver_rows,
        }
    return stats
