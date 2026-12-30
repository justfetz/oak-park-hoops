"""Ask the local warehouse a question in SQL. Read-only: it cannot change the data.

    python pipeline/ask.py --tables
    python pipeline/ask.py "SELECT team, sum(points) AS points FROM events GROUP BY team ORDER BY points DESC"
    python pipeline/ask.py --file question.sql

Build the warehouse first with pipeline/load_games.py.

Requires Python 3.10+ and duckdb.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent


def show(columns: list[str], rows: list[tuple], limit: int) -> None:
    """Print rows as an aligned table."""

    def text(value) -> str:
        if value is None:
            return ""
        if isinstance(value, float):
            return f"{value:.3f}".rstrip("0").rstrip(".") if value == value else "NaN"
        return str(value)

    shown = [[text(value) for value in row] for row in rows[:limit]]
    widths = [max(len(columns[i]), *(len(row[i]) for row in shown)) if shown else len(columns[i]) for i in range(len(columns))]
    numeric = [bool(rows) and all(isinstance(row[i], (int, float)) or row[i] is None for row in rows[:limit]) for i in range(len(columns))]
    print("  ".join(name.rjust(width) if right else name.ljust(width) for name, width, right in zip(columns, widths, numeric)))
    print("  ".join("-" * width for width in widths))
    for row in shown:
        print("  ".join(cell.rjust(width) if right else cell.ljust(width) for cell, width, right in zip(row, widths, numeric)).rstrip())
    if len(rows) > limit:
        print(f"... {len(rows) - limit} more rows. Use --rows to see more.")
    print(f"({len(rows)} row{'' if len(rows) == 1 else 's'})")


def describe(con) -> None:
    """Print every table and view with its row count, its columns and their notes."""
    tables = con.execute("""
        SELECT table_name AS name, 'table' AS kind, comment FROM duckdb_tables() WHERE NOT internal AND NOT temporary
        UNION ALL
        SELECT view_name, 'view', comment FROM duckdb_views() WHERE NOT internal AND NOT temporary
        ORDER BY name
    """).fetchall()
    for name, kind, comment in tables:
        rows = con.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0]
        print(f"\n{name} ({kind}, {rows:,} rows)")
        if comment:
            print(f"  {comment}")
        for column, data_type, note in con.execute(
            "SELECT column_name, data_type, comment FROM duckdb_columns() WHERE table_name = ? ORDER BY column_index", [name]
        ).fetchall():
            print(f"    {column:<26}{data_type:<12}{note or ''}".rstrip())


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ask the local warehouse a question in SQL. Read-only.")
    parser.add_argument("sql", nargs="?", help="the question, as one SQL statement in quotes")
    parser.add_argument("--file", help="read the SQL from this file instead")
    parser.add_argument("--tables", action="store_true", help="list the tables, their columns and what they mean")
    parser.add_argument("--rows", type=int, default=60, help="most rows to print (default 60)")
    parser.add_argument("--db", default=str(ROOT / "data" / "warehouse.duckdb"), help="database file (default data/warehouse.duckdb)")
    args = parser.parse_args(argv)

    db = Path(args.db)
    if not db.exists():
        print(f"No warehouse at {db}. Build it with: python pipeline/load_games.py")
        return 1
    sql = Path(args.file).read_text(encoding="utf-8") if args.file else args.sql
    if not args.tables and not (sql and sql.strip()):
        parser.print_help()
        return 1

    con = duckdb.connect(str(db), read_only=True)
    try:
        if args.tables:
            describe(con)
        if sql and sql.strip():
            try:
                result = con.execute(sql)
            except duckdb.Error as error:
                print(f"That did not run: {error}")
                return 1
            if result.description is None:
                print("Done.")
            else:
                show([column[0] for column in result.description], result.fetchall(), args.rows)
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
