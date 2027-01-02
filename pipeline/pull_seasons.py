"""Pull every team's box-score line for every game of a season: one request per season.

    python pipeline/pull_seasons.py                   the current season
    python pipeline/pull_seasons.py --first 2016      2016-17 through the current season

The NBA's game log covers the whole regular season, including the games the
live play-by-play feed no longer serves. Each row is one team in one game:
shooting, rebounds, turnovers, fouls and points. It has no fast-break or
second-chance points and no play-by-play, so it answers who won each part of
a game, not what happened after a rebound.

Saves one raw JSON file per season under data/raw/gamelog/regular/, which is
not committed. Seasons already saved are skipped, except the current one,
which is always pulled again. A few seconds per season.

Run it on a home computer, like pull_games.py. The files are for private use
on this computer; see "Pull NBA games" in the README before a public page uses
them.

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
from pull_shots import seasons_between

ROOT = Path(__file__).resolve().parent.parent
FEED, KIND = "gamelog", "regular"


def fetch(season: str) -> dict:
    from nba_api.stats.endpoints import leaguegamelog

    endpoint = leaguegamelog.LeagueGameLog(
        season=season,
        player_or_team_abbreviation="T",  # one row per team per game
        season_type_all_star="Regular Season",
        timeout=30,
        get_request=False,
    )
    try:
        endpoint.get_request()
    except ValueError:  # the reply was not JSON
        response = getattr(endpoint, "nba_response", None)
        raise pg.Refused(getattr(response, "_status_code", None), response.get_response() if response is not None else "") from None
    return endpoint.get_dict()


def game_rows(payload: dict) -> list[dict]:
    """The team-game rows in one game log response, as dictionaries keyed by the feed's column names."""
    for result in payload.get("resultSets", []):
        if result.get("name") == "LeagueGameLog":
            return [dict(zip(result["headers"], row)) for row in result["rowSet"]]
    return []


def summarize(payload: dict) -> dict:
    rows = game_rows(payload)
    dates = sorted(str(r["GAME_DATE"])[:10] for r in rows if r.get("GAME_DATE"))
    return {
        "team_games": len(rows),
        "games": len({r.get("GAME_ID") for r in rows}),
        "first": dates[0] if dates else None,
        "last": dates[-1] if dates else None,
        "unfinished": sum(1 for r in rows if r.get("WL") not in ("W", "L")),
    }


def run(seasons: list[str], out_dir: Path, pause: float, current: str, fetch_log=fetch) -> tuple[list[tuple], str | None]:
    """Pull the seasons not saved yet. Returns (one summary row per file on disk, why it stopped early or None)."""
    folder = out_dir / FEED / KIND
    failures_in_a_row, stopped = 0, None
    with open(out_dir / "gamelog_manifest.jsonl", "a", encoding="utf-8") as manifest:
        for season in seasons:
            if (folder / f"{season}.json").exists() and season != current:
                continue
            try:
                payload = pg.with_retries(season, lambda s=season: fetch_log(s))
            except Exception as error:  # noqa: BLE001
                status = f"HTTP {error.status}" if isinstance(error, pg.Refused) else type(error).__name__
                print(f"{season}: the server did not send it ({status}).")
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
            if not game_rows(payload):
                print(f"{season}: the reply had no games in it, so it was not saved.")
            else:
                manifest.write(json.dumps({**pg.save_raw(out_dir, FEED, KIND, season, payload), "season": season}) + "\n")
                manifest.flush()
            time.sleep(pause)

    table = []
    for path in sorted(folder.glob("*.json")):
        s = summarize(json.loads(path.read_text(encoding="utf-8")))
        table.append((path.stem, s["games"], s["team_games"], s["first"], s["last"], s["unfinished"]))
    return table, stopped


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pull every team's box-score line for every game of a season.")
    parser.add_argument("--first", type=int, metavar="YEAR", help="the year the first season to pull started, for example 2016 (default: the current season only)")
    parser.add_argument("--pause", type=float, default=2.0, help="seconds to wait between requests (default 2)")
    parser.add_argument("--out", default=str(ROOT / "data" / "raw"), help="folder for raw files (default data/raw)")
    args = parser.parse_args(argv)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    today = dt.date.today()
    current = pg.season_string(today)
    table, stopped = run(seasons_between(args.first or int(current[:4]), today), out_dir, args.pause, current)

    print(f"{'season':8} {'games':>5} {'rows':>5}  {'first':10}  {'last':10}  not final")
    for season, games, team_games, first, last, unfinished in table:
        print(f"{season:8} {games:>5} {team_games:>5}  {first or '':10}  {last or '':10}  {unfinished}")
    if stopped:
        print(stopped)
        return 1
    print(f"Saved under {out_dir / FEED / KIND}. Next: python pipeline/glass.py --seasons")
    return 0


if __name__ == "__main__":
    sys.exit(main())
