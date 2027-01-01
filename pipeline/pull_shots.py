"""Pull every shot one player has taken, with court coordinates, season by season.

    python pipeline/pull_shots.py 201939 --first 2009                 Stephen Curry, 2009-10 to now
    python pipeline/pull_shots.py 406 --first 1996 --last 2010        Shaquille O'Neal, 1996-97 to 2010-11

The NBA's shot charts start in 1996-97; earlier seasons come back empty. For a
retired player, give --last so the script does not ask for seasons he never
played. Each run also saves the player's season-by-season totals (games, field
goals, free throws) as career.json: one more request.

Saves one raw JSON file per season and season type (regular season, playoffs)
under data/raw/shots/<player id>/, which is not committed. Seasons already saved
are skipped, except the current one, which is always pulled again. About two
requests per season, a few seconds apart.

Run it on a home computer, like pull_games.py. The files are for private use on
this computer; see "Pull NBA games" in the README before a public page uses them.

Requires Python 3.11+ and the packages in pipeline/requirements.txt.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import time
from pathlib import Path

import pull_games as pg

ROOT = Path(__file__).resolve().parent.parent
KINDS = (("Regular Season", "regular"), ("Playoffs", "playoffs"))


def seasons_between(first_year: int, today: dt.date, last_year: int | None = None) -> list[str]:
    """Season labels from the one starting in first_year through last_year, or through the current one."""
    current = int(pg.season_string(today)[:4])
    last_year = current if last_year is None else min(last_year, current)
    return [f"{year}-{str(year + 1)[-2:]}" for year in range(first_year, last_year + 1)]


def fetch_career(person_id: int) -> dict:
    """Season-by-season totals for one player: one request."""
    from nba_api.stats.endpoints import playercareerstats

    endpoint = playercareerstats.PlayerCareerStats(player_id=person_id, per_mode36="Totals", timeout=30, get_request=False)
    try:
        endpoint.get_request()
    except ValueError:
        response = getattr(endpoint, "nba_response", None)
        raise pg.Refused(getattr(response, "_status_code", None), response.get_response() if response is not None else "") from None
    return endpoint.get_dict()


def career_rows(payload: dict, name: str = "SeasonTotalsRegularSeason") -> list[dict]:
    for result in payload.get("resultSets", []):
        if result.get("name") == name:
            return [dict(zip(result["headers"], row)) for row in result["rowSet"]]
    return []


def shot_rows(payload: dict) -> list[dict]:
    """The shots in one shot chart response, as dictionaries keyed by the feed's column names."""
    for result in payload.get("resultSets", []):
        if result.get("name") == "Shot_Chart_Detail":
            return [dict(zip(result["headers"], row)) for row in result["rowSet"]]
    return []


def summarize(payload: dict) -> dict:
    rows = shot_rows(payload)
    threes = [r for r in rows if str(r.get("SHOT_TYPE", "")).startswith("3PT")]
    return {
        "shots": len(rows),
        "made": sum(1 for r in rows if r.get("SHOT_MADE_FLAG") == 1),
        "threes": len(threes),
        "threes_made": sum(1 for r in threes if r.get("SHOT_MADE_FLAG") == 1),
        "with_location": sum(1 for r in rows if r.get("LOC_X") is not None and r.get("LOC_Y") is not None),
        "games": len({r.get("GAME_ID") for r in rows}),
    }


def fetch(person_id: int, season: str, season_type: str) -> dict:
    from nba_api.stats.endpoints import shotchartdetail

    endpoint = shotchartdetail.ShotChartDetail(
        team_id=0,
        player_id=person_id,
        context_measure_simple="FGA",  # every attempt; the default returns made shots only
        season_nullable=season,
        season_type_all_star=season_type,
        timeout=30,
        get_request=False,
    )
    try:
        endpoint.get_request()
    except ValueError:  # the reply was not JSON
        response = getattr(endpoint, "nba_response", None)
        raise pg.Refused(getattr(response, "_status_code", None), response.get_response() if response is not None else "") from None
    return endpoint.get_dict()


def run(person_id: int, seasons: list[str], out_dir: Path, pause: float, current: str, fetch_shots=fetch) -> tuple[list[tuple], str | None]:
    """Pull the seasons not saved yet. Returns (one summary row per file on disk, why it stopped early or None)."""
    folder = out_dir / "shots" / str(person_id)
    failures_in_a_row, stopped = 0, None
    with open(out_dir / "shots_manifest.jsonl", "a", encoding="utf-8") as manifest:
        for season in seasons:
            for season_type, kind in KINDS:
                path = folder / f"{season}_{kind}.json"
                if path.exists() and season != current:
                    continue
                try:
                    payload = pg.with_retries(f"{season} {kind}", lambda s=season, t=season_type: fetch_shots(person_id, s, t))
                except Exception as error:  # noqa: BLE001
                    status = f"HTTP {error.status}" if isinstance(error, pg.Refused) else type(error).__name__
                    print(f"{season} {kind}: the server did not send it ({status}).")
                    failures_in_a_row += 1
                    if failures_in_a_row >= 2:
                        stopped = (
                            f"The NBA's server refused two requests in a row ({status}). Stopping. "
                            f"Wait an hour or more, then run the same line again; seasons already saved are kept."
                        )
                        break
                    time.sleep(pause)
                    continue
                failures_in_a_row = 0
                line = pg.save_raw(out_dir, "shots", str(person_id), f"{season}_{kind}", payload)
                manifest.write(json.dumps({**line, "person_id": person_id, "season": season, "season_type": kind}) + "\n")
                manifest.flush()
                time.sleep(pause)
            if stopped:
                break

    table = []
    for path in sorted(folder.glob("*_*.json")):
        season, kind = path.stem.split("_")
        s = summarize(json.loads(path.read_text(encoding="utf-8")))
        table.append((season, kind, s["games"], s["shots"], s["made"], s["threes"], s["threes_made"], s["with_location"]))
    return table, stopped


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pull every shot one player has taken, with court coordinates.")
    parser.add_argument("person_id", type=int, help="the NBA's id for the player, for example 201939 for Stephen Curry")
    parser.add_argument("--first", type=int, required=True, metavar="YEAR", help="the year the first season to pull started, for example 2009")
    parser.add_argument("--last", type=int, metavar="YEAR", help="the year his last season started, for a retired player (default: the current season)")
    parser.add_argument("--pause", type=float, default=2.0, help="seconds to wait between requests (default 2)")
    parser.add_argument("--out", default=str(ROOT / "data" / "raw"), help="folder for raw files (default data/raw)")
    args = parser.parse_args(argv)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    today = dt.date.today()
    table, stopped = run(args.person_id, seasons_between(args.first, today, args.last), out_dir, args.pause, pg.season_string(today))

    career_path = out_dir / "shots" / str(args.person_id) / "career.json"
    if not stopped and (not career_path.exists() or args.last is None):
        try:
            pg.save_raw(out_dir, "shots", str(args.person_id), "career", pg.with_retries("career totals", lambda: fetch_career(args.person_id)))
        except Exception as error:  # noqa: BLE001
            print(f"Career totals: the server did not send them ({type(error).__name__}). Run the same line again later.")

    print(f"{'season':8} {'type':9} {'games':>5} {'shots':>6} {'made':>5} {'threes':>6} {'3s made':>7} {'located':>7}")
    for row in table:
        print(f"{row[0]:8} {row[1]:9} {row[2]:>5} {row[3]:>6} {row[4]:>5} {row[5]:>6} {row[6]:>7} {row[7]:>7}")
    for kind in ("regular", "playoffs"):
        rows = [r for r in table if r[1] == kind]
        print(f"{'total':8} {kind:9} {sum(r[2] for r in rows):>5} {sum(r[3] for r in rows):>6} {sum(r[4] for r in rows):>5} {sum(r[5] for r in rows):>6} {sum(r[6] for r in rows):>7} {sum(r[7] for r in rows):>7}")
    if career_path.exists():
        # A traded season has a row per team and a TOT row; count it once.
        seasons = [row for row in career_rows(json.loads(career_path.read_text(encoding="utf-8"))) if row.get("TEAM_ABBREVIATION") != "TOT"]
        totals = {key: sum(row.get(key) or 0 for row in seasons) for key in ("GP", "FGM", "FGA", "FTM", "FTA", "PTS")}
        print(f"Career, regular season, from the season totals: {totals['GP']} games, {totals['FGM']} of {totals['FGA']} field goals, {totals['FTM']} of {totals['FTA']} free throws, {totals['PTS']} points.")
    if stopped:
        print(stopped)
        return 1
    print(f"Saved under {out_dir / 'shots' / str(args.person_id)}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
