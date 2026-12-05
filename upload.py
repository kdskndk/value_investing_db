#!/usr/bin/env python3
"""Load a screen CSV into a Postgres (Supabase) table, replacing its contents.

The table keeps only the latest run: inside one transaction it is created if
missing, given any new columns, emptied and refilled. If anything fails the
transaction rolls back and the previous data stays. Keeping the table (instead
of dropping it) preserves Row Level Security policies and grants set in Supabase.

Connection string: $SUPABASE_DB_URL, or the file named by $SUPABASE_DB_URL_FILE
(default /run/secrets/supabase_db_url, which docker-compose mounts).

  python upload.py                          # newest results/screen_*.csv -> public.stock_screen
  python upload.py results/screen_20261205.csv --table stock_screen
"""
from __future__ import annotations

import argparse
import csv
import io
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

TEXT_COLUMNS = {"ticker", "name", "country", "sector", "industry", "verdict", "currency",
                "reporting_currency", "fiscal_years", "balance_sheet_date", "failed_checks",
                "unknown_checks", "flags"}


def connection_string() -> str:
    url = os.environ.get("SUPABASE_DB_URL", "").strip()
    if not url:
        path = Path(os.environ.get("SUPABASE_DB_URL_FILE", "/run/secrets/supabase_db_url"))
        if path.is_file():
            url = path.read_text(encoding="utf-8").strip()
    if not url:
        sys.exit("error: no connection string (set SUPABASE_DB_URL or fill con_string_supabase.txt)")
    return url


def is_number(v: str) -> bool:
    try:
        float(v)
        return True
    except ValueError:
        return False


def column_types(header: list[str], rows: list[list[str]]) -> dict[str, str]:
    types = {}
    for i, col in enumerate(header):
        if col in TEXT_COLUMNS:
            types[col] = "text"
            continue
        vals = [r[i] for r in rows if i < len(r) and r[i] != ""]
        types[col] = "double precision" if all(is_number(v) for v in vals) else "text"
    return types


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("csv", nargs="?", help="CSV to load (default: newest results/screen_*.csv)")
    p.add_argument("--table", default="stock_screen")
    p.add_argument("--schema", default="public")
    p.add_argument("--max-error-share", type=float, default=0.5,
                   help="refuse to replace the table if more than this share of rows are ERROR "
                        "(e.g. Yahoo rate-limited the run)")
    p.add_argument("--check", action="store_true",
                   help="only test the database connection, change nothing")
    a = p.parse_args(argv)

    if a.check:
        import psycopg
        with psycopg.connect(connection_string(), prepare_threshold=None, connect_timeout=15) as conn:
            user, version = conn.execute("select current_user, version()").fetchone()
        print(f"Connection OK: {user} on {version.split(',')[0]}")
        return 0

    if a.csv:
        path = Path(a.csv)
    else:
        found = sorted(Path("results").glob("screen_*.csv"))
        if not found:
            sys.exit("error: no results/screen_*.csv found; run the screener first")
        path = found[-1]

    with path.open(newline="", encoding="utf-8") as fh:
        reader = csv.reader(fh)
        header = next(reader, [])
        rows = list(reader)
    if not header or not rows:
        sys.exit(f"error: {path} has no data rows; table left unchanged")
    if "verdict" in header:
        vi = header.index("verdict")
        errors = sum(1 for r in rows if r[vi] == "ERROR")
        if errors / len(rows) > a.max_error_share:
            sys.exit(f"error: {errors}/{len(rows)} rows are ERROR; table left unchanged "
                     f"(raise --max-error-share to override)")

    import psycopg
    from psycopg import sql

    types = column_types(header, rows)
    fetched_at = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
    table = sql.Identifier(a.schema, a.table)

    buf = io.StringIO()
    w = csv.writer(buf)
    for r in rows:
        w.writerow(list(r) + [""] * (len(header) - len(r)) + [fetched_at.isoformat()])
    cols = header + ["fetched_at"]

    with psycopg.connect(connection_string(), prepare_threshold=None) as conn:
        with conn.cursor() as cur:
            cur.execute(sql.SQL("CREATE TABLE IF NOT EXISTS {} (fetched_at timestamptz)").format(table))
            cur.execute(sql.SQL("ALTER TABLE {} ENABLE ROW LEVEL SECURITY").format(table))
            cur.execute("SELECT column_name, data_type FROM information_schema.columns "
                        "WHERE table_schema = %s AND table_name = %s", (a.schema, a.table))
            existing = dict(cur.fetchall())
            for col in header:
                want = types[col]
                if col not in existing:
                    cur.execute(sql.SQL("ALTER TABLE {} ADD COLUMN {} " + want)
                                .format(table, sql.Identifier(col)))
                elif want == "text" and existing[col] != "text":
                    cur.execute(sql.SQL("ALTER TABLE {} ALTER COLUMN {} TYPE text")
                                .format(table, sql.Identifier(col)))
            cur.execute(sql.SQL("TRUNCATE {}").format(table))
            copy_sql = sql.SQL("COPY {} ({}) FROM STDIN WITH (FORMAT csv, NULL '')").format(
                table, sql.SQL(", ").join(sql.Identifier(c) for c in cols))
            with cur.copy(copy_sql) as cp:
                cp.write(buf.getvalue())
            cur.execute(sql.SQL("SELECT count(*) FROM {}").format(table))
            n = cur.fetchone()[0]
    print(f"Loaded {n} rows from {path} into {a.schema}.{a.table} (previous contents replaced)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
