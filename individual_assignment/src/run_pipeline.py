"""Run the pipeline from start to finish: python -m src.run_pipeline"""
import duckdb

from src.bronze import load_bronze
from src.config import DB_PATH, RAW_DIR, SOURCES, TABLES


def main() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(DB_PATH) as con:
        counts = load_bronze(con, RAW_DIR, SOURCES, TABLES["bronze"])
    for table, n in counts.items():
        print(f"{table}: {n} rows")


if __name__ == "__main__":
    main()
