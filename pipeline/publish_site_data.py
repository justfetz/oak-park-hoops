"""Publish static data files for the site from a team-defense snapshot.

The site never talks to the warehouse. This script runs the answered
questions as SQL against a snapshot and writes the results to site/data/,
where the pages read them.

Usage (from the repository root):

    python pipeline/publish_site_data.py pipeline/snapshots/team_defense_2026-12-26.csv

Today the snapshot is a CSV export of nba.main.team_defense_snapshot. When the
nba_api pipeline exists, the same queries run against the warehouse instead and
this file's CSV loading goes away.

Requires: Python 3.10+, duckdb.
"""

from __future__ import annotations

import datetime as dt
import json
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "site" / "data"
TABLE = "team_defense_snapshot"

SOURCES = [
    {
        "name": "Basketball Reference",
        "covers": "shot shares, field-goal percentage at the rim, attempts, defensive rating",
    },
    {"name": "TeamRankings", "covers": "points in the paint, fast-break points"},
]

LABELS = {
    "team": "Team",
    "pct_of_shots_at_rim": "Opp. shots at rim",
    "rim_attempts_per_game": "Rim attempts / game",
    "pct_of_shots_from_three": "Opp. shots from three",
    "def_rating": "Def. rating",
    "def_rating_rank": "Rank",
    "paint_points_per_game": "Paint points / game",
    "fg_pct_at_rim": "Opp. FG% at rim",
    "fastbreak_points_per_game": "Fast-break points / game",
    "correlation": "Correlation",
    "teams": "Teams",
    "below_average_on_both": "Below average on both",
}
PERCENT_COLUMNS = {"pct_of_shots_at_rim", "pct_of_shots_from_three", "fg_pct_at_rim"}


def pct(value: float) -> str:
    return f"{value:.1f}%"


def num(value: float) -> str:
    return f"{value:.1f}"


# Each answered question: the SQL shown on the site is the SQL that runs here.
# `say` turns the result rows (list of dicts) into the one-line answer.
QUESTIONS = [
    {
        "id": "most-rim-shots",
        "question": "Which defense allows the most shots at the rim?",
        "tags": "rim paint inside close layups dunks shots allowed bulls chicago",
        "sql": f"""SELECT team,
       round(opp_share_of_shots_at_rim * 100, 1) AS pct_of_shots_at_rim,
       opp_rim_attempts_per_game AS rim_attempts_per_game
FROM {TABLE}
ORDER BY opp_share_of_shots_at_rim DESC
LIMIT 5;""",
        "say": lambda r: (
            f"{r[0]['team']}. Opponents take {pct(r[0]['pct_of_shots_at_rim'])} of their shots "
            f"within three feet, about {num(r[0]['rim_attempts_per_game'])} a game. "
            f"{r[1]['team']} is next at {pct(r[1]['pct_of_shots_at_rim'])}."
        ),
    },
    {
        "id": "fewest-threes",
        "question": "Which defense allows the fewest threes?",
        "tags": "three threes 3pt perimeter arc shots allowed bulls chicago spurs timberwolves",
        "sql": f"""SELECT team,
       round(opp_share_of_shots_from_three * 100, 1) AS pct_of_shots_from_three,
       def_rating_rank
FROM {TABLE}
ORDER BY opp_share_of_shots_from_three
LIMIT 5;""",
        "say": lambda r: (
            f"{r[0]['team']}. Only {pct(r[0]['pct_of_shots_from_three'])} of opponent shots are threes. "
            f"{r[1]['team']} ({pct(r[1]['pct_of_shots_from_three'])}) and "
            f"{r[2]['team']} ({pct(r[2]['pct_of_shots_from_three'])}) are close behind."
        ),
    },
    {
        "id": "most-paint-points",
        "question": "Which defenses give up the most points in the paint?",
        "tags": "paint points inside lane allowed bulls chicago clippers kings",
        "sql": f"""SELECT team,
       opp_paint_points_per_game AS paint_points_per_game,
       def_rating_rank
FROM {TABLE}
ORDER BY opp_paint_points_per_game DESC
LIMIT 5;""",
        "say": lambda r: (
            f"{r[0]['team']}, at {num(r[0]['paint_points_per_game'])} a game. "
            f"{r[1]['team']} is second at {num(r[1]['paint_points_per_game'])}."
        ),
    },
    {
        "id": "hardest-at-the-rim",
        "question": "Which defense is hardest to score on at the rim?",
        "tags": "rim protection field goal percentage fg% finish contest blazers timberwolves thunder",
        "sql": f"""SELECT team,
       round(opp_fg_pct_at_rim * 100, 1) AS fg_pct_at_rim,
       round(opp_share_of_shots_at_rim * 100, 1) AS pct_of_shots_at_rim
FROM {TABLE}
ORDER BY opp_fg_pct_at_rim
LIMIT 5;""",
        "say": lambda r: (
            f"{r[0]['team']}. Opponents make {pct(r[0]['fg_pct_at_rim'])} of their shots within three feet. "
            f"{r[1]['team']} ({pct(r[1]['fg_pct_at_rim'])}) and "
            f"{r[2]['team']} ({pct(r[2]['fg_pct_at_rim'])}) follow."
        ),
    },
    {
        "id": "best-defenses",
        "question": "Which are the best defenses by rating?",
        "tags": "best top defense defensive rating rank spurs celtics timberwolves grizzlies",
        "sql": f"""SELECT team,
       def_rating,
       def_rating_rank
FROM {TABLE}
WHERE def_rating_rank <= 5
ORDER BY def_rating, team;""",
        "say": lambda r: (
            f"{r[0]['team']}, allowing {num(r[0]['def_rating'])} points per 100 possessions, "
            f"then {r[1]['team']} ({num(r[1]['def_rating'])}) and {r[2]['team']} ({num(r[2]['def_rating'])})."
        ),
    },
    {
        "id": "threes-versus-rim",
        "question": "Do defenses that allow fewer threes allow more shots at the rim?",
        "tags": "three threes rim tradeoff trade-off correlation relationship league",
        "sql": f"""WITH league AS (
  SELECT avg(opp_share_of_shots_from_three) AS avg_three,
         avg(opp_share_of_shots_at_rim) AS avg_rim
  FROM {TABLE}
)
SELECT round(corr(opp_share_of_shots_from_three, opp_share_of_shots_at_rim), 2) AS correlation,
       count(*) AS teams,
       count(*) FILTER (
         WHERE opp_share_of_shots_from_three < avg_three
           AND opp_share_of_shots_at_rim < avg_rim
       ) AS below_average_on_both
FROM {TABLE}, league;""",
        "say": lambda r: (
            f"Only loosely. Across {r[0]['teams']} defenses the correlation between the two shares is "
            f"{r[0]['correlation']:.2f}. {r[0]['below_average_on_both']} teams allow fewer threes and "
            f"fewer rim attempts than the average defense."
        ),
    },
    {
        "id": "most-fast-break-points",
        "question": "Which defenses allow the most fast-break points?",
        "tags": "fast break fastbreak transition running points allowed jazz pelicans bulls",
        "sql": f"""SELECT team,
       opp_fastbreak_points_per_game AS fastbreak_points_per_game,
       def_rating_rank
FROM {TABLE}
ORDER BY opp_fastbreak_points_per_game DESC
LIMIT 5;""",
        "say": lambda r: (
            f"{r[0]['team']}, at {num(r[0]['fastbreak_points_per_game'])} a game, then "
            f"{r[1]['team']} ({num(r[1]['fastbreak_points_per_game'])}) and "
            f"{r[2]['team']} ({num(r[2]['fastbreak_points_per_game'])})."
        ),
    },
    {
        "id": "chicago-versus-average",
        "question": "How does Chicago's defense compare with the average team?",
        "tags": "bulls chicago compare average league profile rating paint rim three",
        "sql": f"""SELECT team,
       def_rating,
       round(opp_share_of_shots_from_three * 100, 1) AS pct_of_shots_from_three,
       round(opp_share_of_shots_at_rim * 100, 1) AS pct_of_shots_at_rim,
       round(opp_fg_pct_at_rim * 100, 1) AS fg_pct_at_rim,
       opp_paint_points_per_game AS paint_points_per_game
FROM {TABLE}
WHERE team = 'Chicago Bulls'
UNION ALL
SELECT 'Average of 30 teams',
       round(avg(def_rating), 1),
       round(avg(opp_share_of_shots_from_three) * 100, 1),
       round(avg(opp_share_of_shots_at_rim) * 100, 1),
       round(avg(opp_fg_pct_at_rim) * 100, 1),
       round(avg(opp_paint_points_per_game), 1)
FROM {TABLE};""",
        "say": lambda r: (
            f"Chicago allows {num(r[0]['paint_points_per_game'])} points in the paint a game; the average "
            f"defense allows {num(r[1]['paint_points_per_game'])}. Opponents take "
            f"{pct(r[0]['pct_of_shots_at_rim'])} of their shots at the rim against Chicago, compared with "
            f"{pct(r[1]['pct_of_shots_at_rim'])} on average, and make {pct(r[0]['fg_pct_at_rim'])} of them "
            f"(average {pct(r[1]['fg_pct_at_rim'])})."
        ),
    },
]


def write_js(path: Path, key: str, payload: dict) -> None:
    body = json.dumps(payload, indent=1, ensure_ascii=False)
    path.write_text(
        "// Published by pipeline/publish_site_data.py. Do not edit by hand.\n"
        f"window.OPH = window.OPH || {{}};\nwindow.OPH.{key} = {body};\n",
        encoding="utf-8",
    )


def main(snapshot_csv: str) -> None:
    con = duckdb.connect()
    con.execute(f"CREATE TABLE {TABLE} AS SELECT * FROM read_csv(?, header = true)", [snapshot_csv])

    season, as_of, rows = con.execute(
        f"SELECT any_value(season), any_value(as_of_date), count(*) FROM {TABLE}"
    ).fetchone()
    distinct = con.execute(f"SELECT count(DISTINCT (season, as_of_date)) FROM {TABLE}").fetchone()[0]
    if distinct != 1:
        raise SystemExit("Snapshot must hold exactly one season and one as-of date.")
    as_of = as_of.isoformat() if isinstance(as_of, dt.date) else str(as_of)

    teams = con.execute(
        f"""SELECT team,
                   def_rating,
                   def_rating_rank,
                   round(opp_share_of_shots_from_three * 100, 1),
                   round(opp_share_of_shots_at_rim * 100, 1),
                   round(opp_fg_pct_at_rim * 100, 1),
                   opp_paint_points_per_game
            FROM {TABLE} ORDER BY team"""
    ).fetchall()
    averages = con.execute(
        f"""SELECT round(avg(opp_share_of_shots_from_three) * 100, 1),
                   round(avg(opp_share_of_shots_at_rim) * 100, 1)
            FROM {TABLE}"""
    ).fetchone()

    OUT.mkdir(parents=True, exist_ok=True)
    write_js(
        OUT / "defense.js",
        "defense",
        {
            "season": season,
            "asOf": as_of,
            "sources": SOURCES,
            "average": {"threeShare": averages[0], "rimShare": averages[1]},
            "columns": ["team", "defRating", "defRank", "threeShare", "rimShare", "rimFgPct", "paintPoints"],
            "teams": [list(t) for t in teams],
        },
    )

    published = []
    for q in QUESTIONS:
        cur = con.execute(q["sql"])
        cols = [d[0] for d in cur.description]
        records = [dict(zip(cols, row)) for row in cur.fetchall()]
        published.append(
            {
                "id": q["id"],
                "question": q["question"],
                "answer": q["say"](records),
                "tags": q["tags"],
                "columns": [
                    {"key": c, "label": LABELS.get(c, c), "percent": c in PERCENT_COLUMNS} for c in cols
                ],
                "rows": [[rec[c] for c in cols] for rec in records],
                "sql": q["sql"],
            }
        )
    write_js(
        OUT / "answers.js",
        "answers",
        {
            "season": season,
            "asOf": as_of,
            "table": f"nba.main.{TABLE}",
            "tableRows": rows,
            "sources": SOURCES,
            "goldenChecks": {"run": 0, "planned": 10},
            "questions": published,
        },
    )

    sums = con.execute(
        f"""SELECT count(*), sum(games), round(sum(def_rating), 3), sum(def_rating_rank),
                   round(sum(opp_share_of_shots_from_three), 4), round(sum(opp_share_of_shots_at_rim), 4),
                   round(sum(opp_fg_pct_at_rim), 4), round(sum(opp_three_pct), 4),
                   round(sum(opp_fga_per_game), 3), round(sum(opp_rim_attempts_per_game), 3),
                   round(sum(opp_paint_points_per_game), 3), round(sum(opp_fastbreak_points_per_game), 3)
            FROM {TABLE}"""
    ).fetchone()
    print(f"season {season}, as of {as_of}, {rows} teams")
    print("column sums (compare with the warehouse):", sums)
    for q in published:
        print(f"- {q['question']}\n    {q['answer']}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
