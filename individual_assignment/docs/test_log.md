# Test log

One row per check. Record manual checks here; automated checks live in `tests/`.

| # | Date | Layer | What I checked | How | What it showed | What I changed as a result |
|---|---|---|---|---|---|---|
| 1 | 2026-11-18 | Source | The generator code in my Colab copy is unchanged | Compared the `%%writefile` cell in my copy with the module repo's `library_data_generator.ipynb` (SHA-256 of the code) | Identical | None needed |
| 2 | 2026-11-18 | Source | I entered my own ID correctly and the files were not altered when downloaded | Re-ran the generator locally with my ID and compared SHA-256 checksums of every file with my downloaded files (with Claude) | All 4 CSVs and `data_dictionary.md` identical; layout variant A | None needed |
| 3 | 2026-11-18 | Source | Row counts of the generated files | Colab Step 4a output (`df.shape`) | branches 8, items 1,200, members 832, loans 6,060 | Recorded the counts in `README.md` |
| 4 | 2026-11-18 | Source | Data dictionary matches the files | Compared column names in `data_dictionary.md` with each CSV header | Column names match. The dictionary does not give date formats, loan periods by item type, or whether a blank `return_date` means still out or lost | Noted as gaps to handle in silver |
| 5 | 2026-11-18 | Source | Copies in the repo are identical to the generated files | SHA-256 of `data/raw/*.csv` against the generated files | Identical | None needed |
| 6 | 2026-11-18 | Source | DuckDB can read every raw file | `read_csv(..., all_varchar=true)` row count per file in the new `.venv` | Counts 8 / 832 / 1,200 / 6,060 match check 3 | None needed |
| 7 | 2026-11-18 | Raw | First pass at data-quality issues | Pandas profiling run by Claude (duplicates, formats, keys, ranges) | Issue list per table (duplicates, mixed date formats, inconsistent categories, £ signs, orphan keys, return before loan, outlier fines) | To be reproduced by me in `notebooks/01_profiling.ipynb` |
| 8 | 2026-11-21 | Raw | Default pandas NA tokens would not hide real values | Counted cells equal to pandas' default NA strings (`NA`, `null`, `N/A`, …) in every raw CSV | 0 in all four files | Kept `keep_default_na=False` and `dtype=str` when loading |
| 9 | 2026-11-21 | Raw | Row counts in the profiling notebook match the generator output | `assert` on `{table: len(df)}` against the expected counts in `01_profiling.ipynb` | **Failed** first time: I had typed the key `"item"` instead of `"items"`, so the dictionaries did not match although the data were correct | Fixed the key; added an assertion message that prints the actual counts. Now passes |
