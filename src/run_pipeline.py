"""Execute the Zippto Night Owl SQL cleaning pipeline and business questions (Q1-Q12).

Uses Python's built-in sqlite3 engine (zero external DB dependencies).
Produces:
  - data/processed/zippto.db
  - data/processed/orders_clean.csv (cleaned delivered fact table)
  - data/processed/store_nights.csv
  - data/processed/q01_q12_results.json
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"
PROC_DIR = ROOT / "data" / "processed"
SQL_DIR = ROOT / "sql"
DB_PATH = PROC_DIR / "zippto.db"


def load_raw_tables(conn: sqlite3.Connection) -> None:
    """Load raw CSVs and cost_sheet.json verbatim into SQLite."""
    csv_map = {
        "raw_orders": "orders.csv",
        "raw_customers": "customers.csv",
        "raw_stores": "stores.csv",
        "raw_riders": "riders.csv",
        "raw_experiment": "experiment_assignment.csv",
        "cost_rider_by_hour": "cost_rider_by_hour.csv",
    }
    for tbl, fname in csv_map.items():
        df = pd.read_csv(RAW_DIR / fname, low_memory=False)
        df.to_sql(tbl, conn, if_exists="replace", index=False)
        print(f"Loaded {tbl}: {len(df):,} rows")

    with open(RAW_DIR / "cost_sheet.json", "r", encoding="utf-8") as f:
        cs = json.load(f)
    pd.DataFrame([cs]).to_sql("cost_sheet", conn, if_exists="replace", index=False)
    print(f"Loaded cost_sheet: {cs}")


def parse_named_queries(sql_text: str) -> list[tuple[str, str]]:
    """Split sql/02_business_questions.sql into (name, query) pairs using `-- @name:` tags."""
    parts = re.split(r"(?=--\s*@name:\s*)", sql_text)
    queries = []
    for part in parts:
        m = re.match(r"--\s*@name:\s*(\S+)\s*\n(.*)", part, flags=re.DOTALL)
        if m:
            name = m.group(1).strip()
            # Keep clean SQL without trailing section comments
            raw_sql = m.group(2).strip()
            # Cut off comments belonging to the next question at the end
            lines = raw_sql.splitlines()
            while lines and (not lines[-1].strip() or lines[-1].strip().startswith("--")):
                lines.pop()
            clean_sql = "\n".join(lines).strip()
            if clean_sql:
                queries.append((name, clean_sql))
    return queries


def main() -> None:
    PROC_DIR.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()

    conn = sqlite3.connect(DB_PATH)
    try:
        load_raw_tables(conn)

        print("\nExecuting sql/01_clean_and_model.sql ...")
        clean_sql = (SQL_DIR / "01_clean_and_model.sql").read_text(encoding="utf-8")
        conn.executescript(clean_sql)
        conn.commit()
        print("SQL cleaning & dimensional model built successfully.")

        # Export cleaned tables
        foc = pd.read_sql_query("SELECT * FROM fact_orders_clean", conn)
        foc.to_csv(PROC_DIR / "orders_clean.csv", index=False)
        sn = pd.read_sql_query("SELECT * FROM fact_store_nights", conn)
        sn.to_csv(PROC_DIR / "store_nights.csv", index=False)
        print(f"Exported orders_clean.csv ({len(foc):,} rows) and store_nights.csv ({len(sn):,} rows)")

        # Run Q1-Q12
        print("\nExecuting sql/02_business_questions.sql ...")
        bq_text = (SQL_DIR / "02_business_questions.sql").read_text(encoding="utf-8")
        queries = parse_named_queries(bq_text)
        results = {}
        for name, qsql in queries:
            df = pd.read_sql_query(qsql, conn)
            results[name] = {
                "sql": qsql,
                "rows": df.to_dict(orient="records"),
            }
            print(f"\n--- {name} ---")
            print(df.to_string(index=False))

        out_json = PROC_DIR / "q01_q12_results.json"
        with open(out_json, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2)
        print(f"\nSaved all Q1-Q12 results to {out_json}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
