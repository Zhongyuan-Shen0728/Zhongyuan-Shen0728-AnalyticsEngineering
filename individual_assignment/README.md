# IB9SR0 Individual Assignment: Community Library Pipeline

A bronze / silver / gold pipeline for a fictional community library's 2025 data. The gold tables are exported to CSV and used in a Tableau dashboard.

## Data

Generated in the module's Colab notebook (`notebooks/library_data_generator.ipynb`) with my own student ID as the seed. Layout variant: **A** (baseline).

| File | Rows | Columns |
|---|---|---|
| `data/raw/branches.csv` | 8 | 4 |
| `data/raw/items.csv` | 1,200 | 6 |
| `data/raw/members.csv` | 832 | 6 |
| `data/raw/loans.csv` | 6,060 | 8 |

Files in `data/raw/` are kept exactly as generated and are never edited by hand.

## Layout

```
config/settings.yaml   paths and table names (kept apart from the logic)
data/raw/              generated files, unchanged
notebooks/             data generator copy, profiling
src/                   pipeline code
tests/                 checks for each layer
exports/               gold tables as CSV for Tableau
docs/                  test log, AI log, dashboard screenshots
```

## How to run

From the repository root (tested with Python 3.14):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r individual_assignment/requirements.txt
cd individual_assignment
python -m src.run_pipeline
pytest -v
```

`python -m src.run_pipeline` rebuilds `data/library.duckdb` from the raw files every time, so it is safe to run again. The database file is not in git.
