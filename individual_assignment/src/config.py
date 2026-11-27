"""Loads pipeline settings from config/settings.yaml so paths live outside the logic."""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CFG = yaml.safe_load((ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))

RAW_DIR = ROOT / CFG["paths"]["raw_dir"]
DB_PATH = ROOT / CFG["paths"]["database"]
EXPORT_DIR = ROOT / CFG["paths"]["exports_dir"]
SOURCES = CFG["sources"]
TABLES = CFG["tables"]
EXPECTED_COLUMNS = CFG["expected_columns"]
RULES = CFG["rules"]
MAPPINGS = CFG["mappings"]
