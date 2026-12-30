"""Pull finished NBA games and save each game's raw play-by-play and box score.

Run this on a computer the NBA's servers answer, such as a home machine. It only
writes raw JSON files under data/raw/, which is not committed. Loading those
files into the local warehouse is a separate step: pipeline/load_games.py.

    python pipeline/pull_games.py --limit 3 --inspect    first run: three games, and print their shape
    python pipeline/pull_games.py --team GSW WAS         only games involving these teams
    python pipeline/pull_games.py                        every finished game not saved yet
    python pipeline/pull_games.py --lookback-days 3      also pull the last three days again

Games already saved are skipped, so the script can be stopped and run again.
If the NBA's server refuses three games in a row, the script stops by itself and
says whether this computer is being turned away or the feed no longer has games
that old.

The files are for private use on this computer. NBA.com's terms of use limit what
may be published from them; see "Pull NBA games" in the README before a public
page uses them.

Requires Python 3.11+ and the packages in pipeline/requirements.txt.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEDULE_URL = "https://cdn.nba.com/static/json/staticData/scheduleLeagueV2.json"
USER_AGENT = "oak-park-hoops-pipeline/0.1 (+https://oakparkhoops.com)"
FEEDS = ("playbyplay", "boxscore")


def season_string(today: dt.date) -> str:
    """The NBA season a date falls in, written like 2026-27. Seasons start in October."""
    start = today.year if today.month >= 10 else today.year - 1
    return f"{start}-{str(start + 1)[-2:]}"


def games_from_game_finder(payload: dict) -> list[dict]:
    """Finished regular-season games from a stats-site LeagueGameFinder response.

    The response has one row per team per game, so each game appears twice.
    A row with no win/loss mark is a game that has not finished.
    """
    result = payload["resultSets"][0]
    rows = [dict(zip(result["headers"], row)) for row in result["rowSet"]]
    games: dict[str, dict] = {}
    for row in rows:
        if not row.get("WL"):
            continue
        game_id = str(row["GAME_ID"])
        games.setdefault(
            game_id,
            {"game_id": game_id, "game_date": str(row["GAME_DATE"])[:10], "matchup": row.get("MATCHUP")},
        )
    return sorted(games.values(), key=lambda g: (g["game_date"], g["game_id"]))


def games_from_schedule(payload: dict) -> list[dict]:
    """Finished regular-season games from the league schedule file. Status 3 means final."""
    games = []
    for day in payload["leagueSchedule"]["gameDates"]:
        for game in day["games"]:
            game_id = str(game.get("gameId", ""))
            if game.get("gameStatus") != 3 or not game_id.startswith("002"):
                continue
            away = (game.get("awayTeam") or {}).get("teamTricode")
            home = (game.get("homeTeam") or {}).get("teamTricode")
            date = str(game.get("gameDateEst") or game.get("gameDateTimeUTC") or "")[:10]
            games.append({"game_id": game_id, "game_date": date, "matchup": f"{away} @ {home}"})
    return sorted(games, key=lambda g: (g["game_date"], g["game_id"]))


def matchup_teams(matchup: str | None) -> set[str]:
    """The two team codes in a matchup written like 'LAL vs. HOU' or 'BOS @ CHI'."""
    return set(re.findall(r"\b[A-Z]{3}\b", matchup or ""))


def games_for_teams(games: list[dict], teams: list[str]) -> list[dict]:
    """Only the games that involve at least one of the given team codes."""
    wanted = {team.upper() for team in teams}
    return [game for game in games if matchup_teams(game.get("matchup")) & wanted]


def describe_playbyplay(payload: dict) -> dict:
    """The shape of one play-by-play response, for designing the events and shots tables."""
    actions = (payload.get("game") or {}).get("actions") or []
    shots = [a for a in actions if a.get("actionType") in ("2pt", "3pt")]
    return {
        "actions": len(actions),
        "action_types": sorted({str(a.get("actionType")) for a in actions}),
        "action_fields": sorted({key for a in actions for key in a}),
        "shots": len(shots),
        "shots_with_x_and_y": sum(1 for a in shots if a.get("x") is not None and a.get("y") is not None),
        "shots_with_distance": sum(1 for a in shots if a.get("shotDistance") is not None),
        "shot_sub_types": sorted({str(a.get("subType")) for a in shots}),
        "qualifiers": sorted({str(q) for a in actions for q in (a.get("qualifiers") or [])}),
        "example_shot": shots[0] if shots else None,
    }


def describe_boxscore(payload: dict) -> dict:
    """The shape of one box score response, for designing the games and team tables."""
    game = payload.get("game") or {}
    home = game.get("homeTeam") or {}
    players = home.get("players") or []
    return {
        "status": game.get("gameStatusText"),
        "game_fields": sorted(game),
        "team_stat_fields": sorted(home.get("statistics") or {}),
        "players_on_home_team": len(players),
        "player_stat_fields": sorted((players[0].get("statistics") or {}) if players else {}),
    }


def save_raw(out_dir: Path, feed: str, season: str, game_id: str, payload: dict) -> dict:
    """Write one response as it came, and return its manifest line."""
    path = out_dir / feed / season / f"{game_id}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    partial = path.with_name(path.name + ".partial")
    partial.write_bytes(body)
    partial.replace(path)
    return {
        "game_id": game_id,
        "feed": feed,
        "season": season,
        "fetched_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "bytes": len(body),
        "sha256": hashlib.sha256(body).hexdigest(),
        "path": path.relative_to(out_dir).as_posix(),
    }


def games_to_pull(games: list[dict], out_dir: Path, season: str, today: dt.date, lookback_days: int) -> list[dict]:
    """Newest first: games with a feed missing, plus games played within the lookback window."""
    cutoff = (today - dt.timedelta(days=lookback_days)).isoformat()
    wanted = []
    for game in sorted(games, key=lambda g: (g["game_date"], g["game_id"]), reverse=True):
        missing = [f for f in FEEDS if not (out_dir / f / season / f"{game['game_id']}.json").exists()]
        recent = lookback_days > 0 and game["game_date"] >= cutoff
        if missing or recent:
            wanted.append({**game, "feeds": list(FEEDS) if recent else missing})
    return wanted


class Refused(Exception):
    """The server answered, but not with the game: a block, a rate limit or a missing file."""

    def __init__(self, status, body: str = ""):
        self.status = status
        self.body = " ".join((body or "").split())[:100]
        super().__init__(f"HTTP {status}: {self.body}")


def with_retries(label: str, call, tries: int = 3, pause: float = 2.0):
    for attempt in range(1, tries + 1):
        try:
            return call()
        except Refused:
            raise  # asking again straight away does not help, and is not polite
        except Exception as error:  # noqa: BLE001
            if attempt == tries:
                raise
            print(f"  {label}: attempt {attempt} failed ({type(error).__name__}). Trying again.")
            time.sleep(pause * attempt)


def list_games(season: str) -> tuple[list[dict], str]:
    """Finished games this season: the stats site first, the schedule file if that fails."""
    try:
        from nba_api.stats.endpoints import leaguegamefinder

        payload = with_retries(
            "game list from the stats site",
            lambda: leaguegamefinder.LeagueGameFinder(
                league_id_nullable="00",
                season_nullable=season,
                season_type_nullable="Regular Season",
                timeout=30,
            ).get_dict(),
        )
        return games_from_game_finder(payload), "stats.nba.com LeagueGameFinder"
    except Exception as error:  # noqa: BLE001
        print(f"The stats site did not give a game list ({type(error).__name__}: {str(error)[:120]}).")
        print("Falling back to the league schedule file.")
        import requests

        response = with_retries(
            "schedule file",
            lambda: requests.get(SCHEDULE_URL, headers={"User-Agent": USER_AGENT, "Accept": "application/json"}, timeout=30),
        )
        response.raise_for_status()
        return games_from_schedule(response.json()), "cdn.nba.com schedule file"


def fetch(feed: str, game_id: str) -> dict:
    from nba_api.live.nba.endpoints import boxscore, playbyplay

    endpoint = (playbyplay.PlayByPlay if feed == "playbyplay" else boxscore.BoxScore)(game_id, timeout=30, get_request=False)
    try:
        endpoint.get_request()
    except ValueError:  # the reply was not JSON: an error page instead of the game
        response = getattr(endpoint, "nba_response", None)
        body = response.get_response() if response is not None else ""
        raise Refused(getattr(response, "_status_code", None), body) from None
    return endpoint.get_dict()


def newest_saved_game(out_dir: Path, season: str) -> str | None:
    """The id of the most recent game whose box score is already on disk."""
    saved = sorted(path.stem for path in (out_dir / "boxscore" / season).glob("*.json"))
    return saved[-1] if saved else None


def explain_refusals(out_dir: Path, season: str, game: dict, status, fetch_feed) -> str:
    """Why the server is refusing: ask once for a game it has already given us."""
    known = newest_saved_game(out_dir, season)
    if known is None:
        return f"The NBA's server refused three games in a row (HTTP {status}). Stopping. Wait an hour or more before trying again."
    try:
        fetch_feed("boxscore", known)
    except Exception:  # noqa: BLE001
        return (
            f"The NBA's server is refusing every request from this computer right now (HTTP {status}), "
            f"including a game it gave us earlier. That is usually a limit on how fast or how much one computer may ask. "
            f"Stopping. Wait an hour or more, then run this again with a slower pace, for example --pause 4."
        )
    return (
        f"The NBA's server still answers for a recent game ({known}), so this computer is not being turned away. "
        f"Its live feed does not have the older games this run asked for (HTTP {status} from {game['game_date']} back). "
        f"Stopping. Games that old need a different source."
    )


def run_pull(wanted: list[dict], out_dir: Path, season: str, pause: float, inspect: bool, fetch_feed=fetch) -> tuple[int, list, str | None]:
    """Pull the wanted games. Returns (files saved, failures, why it stopped early or None)."""
    saved, failed, inspected, refused_in_a_row, stopped = 0, [], False, 0, None
    with open(out_dir / "manifest.jsonl", "a", encoding="utf-8") as manifest:
        for number, game in enumerate(wanted, start=1):
            print(f"[{number}/{len(wanted)}] {game['game_date']} {game['matchup']} ({game['game_id']})")
            payloads, refused_status = {}, None
            for feed in game["feeds"]:
                try:
                    payloads[feed] = with_retries(f"{feed} {game['game_id']}", lambda f=feed: fetch_feed(f, game["game_id"]))
                except Refused as error:
                    refused_status = error.status
                    failed.append((game["game_id"], feed, str(error)))
                    print(f"  {feed}: the server did not send the game (HTTP {error.status}).")
                    time.sleep(pause)
                    continue
                except Exception as error:  # noqa: BLE001
                    failed.append((game["game_id"], feed, f"{type(error).__name__}: {str(error)[:120]}"))
                    print(f"  {feed}: gave up ({type(error).__name__}).")
                    continue
                manifest.write(json.dumps(save_raw(out_dir, feed, season, game["game_id"], payloads[feed])) + "\n")
                manifest.flush()
                saved += 1
                time.sleep(pause)
            if inspect and not inspected and payloads:
                shape = {"game": game}
                if "playbyplay" in payloads:
                    shape["playbyplay"] = describe_playbyplay(payloads["playbyplay"])
                if "boxscore" in payloads:
                    shape["boxscore"] = describe_boxscore(payloads["boxscore"])
                (out_dir / "_inspect.json").write_text(json.dumps(shape, indent=1), encoding="utf-8")
                print(json.dumps(shape, indent=1))
                inspected = True
            refused_in_a_row = refused_in_a_row + 1 if refused_status is not None and not payloads else 0
            if refused_in_a_row >= 3:
                stopped = explain_refusals(out_dir, season, game, refused_status, fetch_feed)
                break
    return saved, failed, stopped


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pull raw NBA play-by-play and box scores into data/raw/.")
    parser.add_argument("--season", default=season_string(dt.date.today()), help="for example 2026-27 (default: the current season)")
    parser.add_argument("--team", nargs="+", metavar="CODE", help="only games involving these teams, by three-letter code, for example GSW WAS")
    parser.add_argument("--limit", type=int, default=None, help="pull at most this many games, newest first")
    parser.add_argument("--lookback-days", type=int, default=0, help="also pull games from the last N days again, to catch stat corrections")
    parser.add_argument("--pause", type=float, default=1.5, help="seconds to wait between requests (default 1.5)")
    parser.add_argument("--out", default=str(ROOT / "data" / "raw"), help="folder for raw files (default data/raw)")
    parser.add_argument("--inspect", action="store_true", help="print the shape of the first game pulled and save it to _inspect.json")
    args = parser.parse_args(argv)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    games, source = list_games(args.season)
    print(f"{len(games)} finished regular-season games in {args.season} (from {source}).")
    if args.team:
        codes = [code.upper() for code in args.team]
        known = set().union(*(matchup_teams(game.get("matchup")) for game in games)) if games else set()
        unknown = [code for code in codes if code not in known]
        if unknown:
            print(f"No finished games found for: {', '.join(unknown)}. Team codes are three letters, such as GSW.")
        games = games_for_teams(games, codes)
        print(f"{len(games)} of them involve {', '.join(codes)}.")
    wanted = games_to_pull(games, out_dir, args.season, dt.date.today(), args.lookback_days)
    if args.limit is not None:
        wanted = wanted[: args.limit]
    print(f"{len(wanted)} to pull now.")

    saved, failed, stopped = run_pull(wanted, out_dir, args.season, args.pause, args.inspect)

    print(f"Saved {saved} files under {out_dir}.")
    if stopped:
        print(stopped)
    else:
        for game_id, feed, why in failed:
            print(f"FAILED {game_id} {feed}: {why}")
    if saved or newest_saved_game(out_dir, args.season):
        print("Next: python pipeline/load_games.py")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
