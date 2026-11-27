"""Run the pipeline from start to finish: python -m src.run_pipeline"""
import duckdb

from src.bronze import load_bronze
from src.config import DB_PATH, EXPECTED_COLUMNS, MAPPINGS, RAW_DIR, RULES, SOURCES, TABLES
from src.silver import build_silver


def main() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(DB_PATH) as con:
        bronze_counts = load_bronze(con, RAW_DIR, SOURCES, TABLES["bronze"])
        silver_stats = build_silver(con, TABLES["bronze"], TABLES["silver"],
                                    EXPECTED_COLUMNS, RULES, MAPPINGS)
    for table, n in bronze_counts.items():
        print(f"{table}: {n} rows")
    for table, s in silver_stats.items():
        print(f"{table}: {s['silver_rows']} rows "
              f"(bronze {s['bronze_rows']}, exact duplicates removed {s['exact_duplicates_removed']}, "
              f"near duplicates merged {s['near_duplicates_merged']})")


if __name__ == "__main__":
    main()
