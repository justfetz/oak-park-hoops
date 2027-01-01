"""Turn one player's raw shot files into the data file a visual reads.

    python pipeline/build_threes.py 201939 --out site/visuals/range/data.js
    python pipeline/build_threes.py 406 --all-shots --var PAINT_DATA --out site/visuals/paint/data.js

With --all-shots every field-goal attempt is kept, not only the threes. If the
player's season totals were saved (career.json), they are added too, with a
traded season counted once.

Reads data/raw/shots/<player id>/ (saved by pull_shots.py), keeps the
three-point attempts, puts them in the order they were taken and writes them as
one compact JavaScript file: window.RANGE_DATA. Each shot keeps its date,
season, opponent, court location, distance, period and whether it went in.

Court locations are the NBA's: tenths of a foot from the center of the basket,
x across the floor and y toward midcourt.
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import sys
from pathlib import Path

import pull_shots as ps

ROOT = Path(__file__).resolve().parent.parent
SAME_FRANCHISE = {"NJN": "BKN", "NOH": "NOP", "NOK": "NOP", "SEA": "OKC", "VAN": "MEM", "CHH": "CHA"}
NO_LOCATION = 9999


def day(text: str) -> dt.date:
    return dt.date(int(text[:4]), int(text[4:6]), int(text[6:8]))


def career(folder: Path) -> dict | None:
    """Season totals from career.json, one row per season. A traded season's team rows are merged."""
    path = folder / "career.json"
    if not path.exists():
        return None
    payload = json.loads(path.read_text(encoding="utf-8"))
    out = {}
    for kind, name in (("regular", "SeasonTotalsRegularSeason"), ("playoffs", "SeasonTotalsPostSeason")):
        seasons: dict[str, dict] = {}
        for row in ps.career_rows(payload, name):
            if row.get("TEAM_ABBREVIATION") == "TOT":
                continue
            season = seasons.setdefault(row["SEASON_ID"], {"season": row["SEASON_ID"], "team": [], "gp": 0, "fgm": 0, "fga": 0, "ftm": 0, "fta": 0, "pts": 0})
            season["team"].append(row["TEAM_ABBREVIATION"])
            for key, column in (("gp", "GP"), ("fgm", "FGM"), ("fga", "FGA"), ("ftm", "FTM"), ("fta", "FTA"), ("pts", "PTS")):
                season[key] += row.get(column) or 0
        out[kind] = [dict(row, team="/".join(row["team"])) for _, row in sorted(seasons.items())]
    return out


def build(raw_dir: Path, person_id: int, threes_only: bool = True) -> dict:
    folder = raw_dir / "shots" / str(person_id)
    rows = []
    for path in sorted(folder.glob("*_*.json")):
        season, kind = path.stem.split("_")
        for row in ps.shot_rows(json.loads(path.read_text(encoding="utf-8"))):
            if not threes_only or str(row.get("SHOT_TYPE", "")).startswith("3PT"):
                rows.append({**row, "season": season, "playoffs": kind == "playoffs"})
    if not rows:
        raise SystemExit(f"No shots found under {folder}. Run pull_shots.py first.")

    # A team's own code is the one that appears in every one of its games.
    seen: dict[int, collections.Counter] = collections.defaultdict(collections.Counter)
    for row in rows:
        seen[row["TEAM_ID"]].update((row["HTM"], row["VTM"]))
    own = {team: counts.most_common(1)[0][0] for team, counts in seen.items()}

    rows.sort(key=lambda r: (r["GAME_DATE"], r["GAME_ID"], r["PERIOD"], -(r["MINUTES_REMAINING"] * 60 + r["SECONDS_REMAINING"]), r["GAME_EVENT_ID"]))
    first = day(rows[0]["GAME_DATE"])
    seasons = sorted({r["season"] for r in rows})
    opponent = lambda r: SAME_FRANCHISE.get(r["VTM"] if r["HTM"] == own[r["TEAM_ID"]] else r["HTM"], r["VTM"] if r["HTM"] == own[r["TEAM_ID"]] else r["HTM"])
    teams = sorted({opponent(r) for r in rows})

    columns: dict[str, list[int]] = {key: [] for key in ("d", "s", "o", "x", "y", "ft", "q", "f")}
    made_regular, marks = 0, []
    for index, r in enumerate(rows):
        located = r.get("LOC_X") is not None and r.get("LOC_Y") is not None
        home = r["HTM"] == own[r["TEAM_ID"]]
        made = r["SHOT_MADE_FLAG"] == 1
        columns["d"].append((day(r["GAME_DATE"]) - first).days)
        columns["s"].append(seasons.index(r["season"]))
        columns["o"].append(teams.index(opponent(r)))
        columns["x"].append(r["LOC_X"] if located else NO_LOCATION)
        columns["y"].append(r["LOC_Y"] if located else NO_LOCATION)
        columns["ft"].append(r["SHOT_DISTANCE"] if r.get("SHOT_DISTANCE") is not None else -1)
        columns["q"].append(r["PERIOD"])
        columns["f"].append((1 if made else 0) + (2 if r["playoffs"] else 0) + (4 if home else 0))
        if made and not r["playoffs"]:
            made_regular += 1
            if made_regular == 1 or made_regular % 1000 == 0:
                marks.append({"n": made_regular, "i": index})

    count = lambda playoffs, made_only: sum(1 for r in rows if r["playoffs"] == playoffs and (r["SHOT_MADE_FLAG"] == 1 or not made_only))
    return {
        "player": rows[0].get("PLAYER_NAME"),
        "person_id": person_id,
        "first_day": first.isoformat(),
        "through": day(rows[-1]["GAME_DATE"]).isoformat(),
        "seasons": seasons,
        "teams": teams,
        "no_location": NO_LOCATION,
        "flags": "1 made, 2 playoffs, 4 home",
        "totals": {"regular": {"made": count(False, True), "taken": count(False, False)}, "playoffs": {"made": count(True, True), "taken": count(True, False)}},
        "regular_season_marks": marks,
        "career": career(folder),
        "shots": columns,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Turn one player's raw shot files into the data file a visual reads.")
    parser.add_argument("person_id", type=int)
    parser.add_argument("--raw", default=str(ROOT / "data" / "raw"), help="folder of raw files (default data/raw)")
    parser.add_argument("--out", required=True, help="the JavaScript file to write")
    parser.add_argument("--pulled", default=dt.date.today().isoformat(), help="the date the shots were pulled (default today)")
    parser.add_argument("--all-shots", action="store_true", help="keep every field-goal attempt, not only the threes")
    parser.add_argument("--var", default="RANGE_DATA", help="the JavaScript variable to write (default RANGE_DATA)")
    args = parser.parse_args(argv)

    data = build(Path(args.raw), args.person_id, threes_only=not args.all_shots)
    data["pulled"] = args.pulled
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("// Written by pipeline/build_threes.py. Source: NBA.com shot charts.\nwindow." + args.var + " = " + json.dumps(data, separators=(",", ":")) + ";\n", encoding="utf-8")
    totals = data["totals"]
    print(f"{data['player']}: {len(data['shots']['d'])} {'shots' if args.all_shots else 'threes'} through {data['through']}. Regular season {totals['regular']['made']} of {totals['regular']['taken']}; playoffs {totals['playoffs']['made']} of {totals['playoffs']['taken']}.")
    print(f"Wrote {out} ({out.stat().st_size // 1024} KB).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
