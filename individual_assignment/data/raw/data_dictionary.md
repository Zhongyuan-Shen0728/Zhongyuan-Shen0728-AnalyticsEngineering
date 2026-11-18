# Data dictionary

Fictional data for a community library service, calendar year 2025.

- **branches.csv**: branch_id, branch_name, area, opened_year
- **members.csv**: member_id, join_date, age_band, membership_type (Junior / Standard / Concession), home_branch_id, postcode
- **items.csv**: item_id, title, item_type, category, replacement_cost (GBP), home_branch_id
- **loans.csv**: loan_id, member_id, item_id, branch_id (branch where the loan was made), loan_date, due_date, return_date (blank = not returned), fine_charged (GBP)

The files are exactly as exported from the library's systems. Checking them before you rely on them is part of the task.
