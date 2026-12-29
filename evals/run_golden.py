"""Score a text-to-SQL system against the golden questions.

Usage, from the repository root:

    python evals/run_golden.py pipeline/snapshots/team_defense_2026-12-26.csv \
        evals/generated/2026-12-29-prompt_sql.json evals/results/2026-12-29-prompt_sql.json

The second argument is a JSON file holding the SQL the system under test wrote
for each golden question: {"system": "...", "run_on": "YYYY-MM-DD", "sql": {id: sql}}.

For each question this runs the hand-written expected_sql and the generated SQL
against the same snapshot and compares the answers. Generated SQL runs in an
in-memory database with file and network access switched off.

Requires: Python 3.10+, duckdb.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import duckdb

HERE = Path(__file__).resolve().parent


def is_number(value) -> bool:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return False
    try:
        float(value)
    except (TypeError, ValueError):
        return False
    return True


def main(snapshot_csv: str, generated_path: str, out_path: str | None = None) -> int:
    golden = json.loads((HERE / "golden_questions.json").read_text(encoding="utf-8"))
    generated = json.loads(Path(generated_path).read_text(encoding="utf-8"))

    con = duckdb.connect()
    con.execute("ATTACH ':memory:' AS nba")
    con.execute("USE nba")
    con.execute("CREATE TABLE team_defense_snapshot AS SELECT * FROM read_csv(?, header = true)", [snapshot_csv])
    con.execute("SET enable_external_access = false")

    results = []
    for q in golden["questions"]:
        expected = con.execute(q["expected_sql"]).fetchone()[0]
        sql = generated["sql"].get(q["id"])
        got, problem, passed = None, None, False
        if not sql:
            problem = "no SQL was generated"
        else:
            try:
                row = con.execute(sql).fetchone()
            except Exception as error:  # noqa: BLE001
                problem = str(error).splitlines()[0][:200]
            else:
                if row is None:
                    problem = "the query returned no rows"
                else:
                    got = [float(v) if is_number(v) else v for v in row]
                    if q["kind"] == "leader":
                        passed = expected in [v for v in row if isinstance(v, str)]
                    else:
                        tolerance = q.get("tolerance", 0) + 1e-9
                        passed = any(is_number(v) and abs(float(v) - float(expected)) <= tolerance for v in row)
                    if not passed:
                        problem = "the first row does not hold the expected answer"
        results.append(
            {
                "id": q["id"],
                "question": q["question"],
                "kind": q["kind"],
                "expected": float(expected) if is_number(expected) else expected,
                "got_first_row": got,
                "passed": passed,
                "problem": problem,
                "generated_sql": sql,
            }
        )

    passed_count = sum(r["passed"] for r in results)
    report = {
        "system": generated.get("system"),
        "run_on": generated.get("run_on"),
        "snapshot": Path(snapshot_csv).name,
        "passed": passed_count,
        "total": len(results),
        "results": results,
    }
    if out_path:
        Path(out_path).parent.mkdir(parents=True, exist_ok=True)
        Path(out_path).write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    for r in results:
        print(("PASS " if r["passed"] else "FAIL ") + r["question"] + ("" if r["passed"] else f"  [{r['problem']}]"))
    print(f"{passed_count} of {len(results)} golden questions passed ({report['system']})")
    return 0


if __name__ == "__main__":
    if len(sys.argv) not in (3, 4):
        raise SystemExit(__doc__)
    raise SystemExit(main(*sys.argv[1:]))
