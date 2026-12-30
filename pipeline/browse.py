"""Open the local warehouse in DuckDB's own query window, in your browser.

    python pipeline/browse.py

The window is DuckDB's built-in UI: databases and tables on the left, SQL
notebooks on the right. The warehouse is attached read-only under the name nba,
so nothing run there can change it. Query a table as nba.games, or run USE nba;
once in a notebook and then write plain table names.

Notebooks you write are kept in data/ui.duckdb. Leave this terminal open while
you use the window, and press Enter here to close it. The first run downloads
DuckDB's UI extension, so it needs the internet once.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Open the local warehouse in DuckDB's query window.")
    parser.add_argument("--db", default=str(ROOT / "data" / "warehouse.duckdb"), help="database file (default data/warehouse.duckdb)")
    args = parser.parse_args(argv)

    db = Path(args.db)
    if not db.exists():
        print(f"No warehouse at {db}. Build it with: python pipeline/load_games.py")
        return 1

    con = duckdb.connect(str(db.with_name("ui.duckdb")))
    try:
        con.execute(f"ATTACH '{db.as_posix().replace(chr(39), chr(39) * 2)}' AS nba (READ_ONLY)")
        try:
            con.execute("CALL start_ui()")
        except duckdb.Error as error:
            print(f"The query window did not start: {error}")
            return 1
        print("The query window is open in your browser (http://localhost:4213).")
        print("The warehouse is the database named nba, read-only. Try: FROM nba.games LIMIT 10;")
        try:
            input("Press Enter here to close it. ")
        except (EOFError, KeyboardInterrupt):
            pass
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
