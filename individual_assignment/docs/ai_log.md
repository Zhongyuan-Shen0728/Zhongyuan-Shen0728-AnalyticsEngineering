# AI log

Tools used:

- **Claude** (Anthropic), via the Claude Code desktop app: planning, explaining the data generator, checking my generated files, setting up the repository, reviewing my code.
- **GitHub Copilot** inline chat in VS Code (model: MAI Code 2 Flash): used once, by accident, when pasting `src/config.py` (see 2026-11-21).
- **Deepseek Harness**: asked for a second opinion on my profiling set-up code (see 2026-11-21).

Full prompt transcripts are kept separately and will go in the appendix.

| Date | Tool | What I asked | What the AI produced | What I did with it (accepted / changed / rejected) and how I checked |
|---|---|---|---|---|
| 2026-11-16 | Claude | Where is the Colab notebook? | Searched the public module GitHub repo; the notebook was not there at the time | Found the link myself later (`library_data_generator.ipynb` in the module repo). |
| 2026-11-18 | Claude | Explain the data generator notebook | Summary of the steps and of the five layout variants (last digit of the ID) | Accepted. My ID ends in 1, so variant A; the data dictionary I got matches the baseline layout. |
| 2026-11-18 | Claude | Set up the repository skeleton and environment | Cloned the repo; created folders, `.gitignore`, `config/settings.yaml`, README, log templates; set git name and the GitHub no-reply email; created `.venv` and installed pinned packages; first commit `20d31f9` (marked Co-Authored-By Claude) | Accepted. Pushed the commit myself and checked on GitHub that it is linked to my account. AI noticed DuckDB 2.0 removed `.fetchone()` on relations, so older tutorial code may fail. |
| 2026-11-21 | Deepseek Harness | Review my profiling set-up code | Six suggestions: (1) read paths from `settings.yaml` via `src/config.py`; (2) tuple unpacking risks silent misalignment, use a dict; (3) add `encoding="utf-8"` because of `£`; (4) assert row counts; (5) check the set of raw files; (6) comment why `keep_default_na=False` | Checked each one with Claude. **Accepted** 1 and 6. **Changed** 2: used a dict, but rejected the reason; with a fixed list of names a count mismatch raises `ValueError`, it is not silent. **Changed** 3: kept the argument, but rejected the reason; `pd.read_csv` already defaults to UTF-8 on every platform. **Changed** 4: kept the hard-coded count only in the profiling notebook, because the pipeline must work on next month's data. **Deferred** 5 to the bronze layer. Checked 6: none of the raw CSVs contain default NA tokens such as `NA` or `null`. |
| 2026-11-21 | GitHub Copilot | (Accidental) pasted Claude's `src/config.py` code into Copilot's "Generate code" box instead of the file | Copilot inserted the same code as a pending edit | Accepted with Keep; compared line by line with the original, identical. |
