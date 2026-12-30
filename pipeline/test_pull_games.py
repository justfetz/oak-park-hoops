"""Offline checks for pull_games.py. No network.

    python pipeline/test_pull_games.py

The sample responses below are small stand-ins written from the nba_api
documentation. Replace them with trimmed real responses after the first pull.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import io
import json
import tempfile
from pathlib import Path

import pull_games as pg

GAME_FINDER = {
    "resultSets": [
        {
            "headers": ["TEAM_ABBREVIATION", "GAME_ID", "GAME_DATE", "MATCHUP", "WL"],
            "rowSet": [
                ["CHI", "0022600420", "2026-12-26", "CHI vs. BOS", "L"],
                ["BOS", "0022600420", "2026-12-26", "BOS @ CHI", "W"],
                ["SAS", "0022600431", "2026-12-28", "SAS vs. MIN", "W"],
                ["MIN", "0022600431", "2026-12-28", "MIN @ SAS", "L"],
                ["UTA", "0022600440", "2026-12-29", "UTA vs. DEN", None],
            ],
        }
    ]
}

SCHEDULE = {
    "leagueSchedule": {
        "gameDates": [
            {
                "games": [
                    {"gameId": "0022600420", "gameStatus": 3, "gameDateEst": "2026-12-26T00:00:00Z", "homeTeam": {"teamTricode": "CHI"}, "awayTeam": {"teamTricode": "BOS"}},
                    {"gameId": "0012600001", "gameStatus": 3, "gameDateEst": "2026-10-05T00:00:00Z", "homeTeam": {"teamTricode": "LAL"}, "awayTeam": {"teamTricode": "PHX"}},
                    {"gameId": "0022600440", "gameStatus": 1, "gameDateEst": "2026-12-29T00:00:00Z", "homeTeam": {"teamTricode": "UTA"}, "awayTeam": {"teamTricode": "DEN"}},
                ]
            }
        ]
    }
}

PLAY_BY_PLAY = {
    "game": {
        "gameId": "0022600420",
        "actions": [
            {"actionNumber": 2, "actionType": "jumpball", "qualifiers": []},
            {"actionNumber": 4, "actionType": "2pt", "subType": "Layup", "x": 6.1, "y": 48.2, "shotDistance": 2.3, "qualifiers": ["pointsinthepaint", "fastbreak"]},
            {"actionNumber": 7, "actionType": "3pt", "subType": "Jump Shot", "x": 28.0, "y": 80.5, "shotDistance": 25.1, "qualifiers": []},
            {"actionNumber": 9, "actionType": "rebound", "qualifiers": ["defensive"]},
        ],
    }
}

BOX_SCORE = {
    "game": {
        "gameId": "0022600420",
        "gameStatusText": "Final",
        "homeTeam": {
            "statistics": {"points": 104, "pointsInThePaint": 52, "pointsFastBreak": 14},
            "players": [{"personId": 1, "statistics": {"points": 20, "minutes": "PT34M"}}],
        },
    }
}


def test_season_string():
    assert pg.season_string(dt.date(2026, 12, 29)) == "2026-27"
    assert pg.season_string(dt.date(2027, 4, 1)) == "2026-27"
    assert pg.season_string(dt.date(2026, 10, 1)) == "2026-27"
    assert pg.season_string(dt.date(2026, 9, 30)) == "2025-26"


def test_game_lists():
    finder = pg.games_from_game_finder(GAME_FINDER)
    assert [g["game_id"] for g in finder] == ["0022600420", "0022600431"], "one row per game, unfinished games left out"
    assert finder[0]["game_date"] == "2026-12-26"
    schedule = pg.games_from_schedule(SCHEDULE)
    assert [g["game_id"] for g in schedule] == ["0022600420"], "finals only, regular season only"
    assert schedule[0]["matchup"] == "BOS @ CHI" and schedule[0]["game_date"] == "2026-12-26"


def test_team_filter():
    assert pg.matchup_teams("LAL vs. HOU") == {"LAL", "HOU"}
    assert pg.matchup_teams("BOS @ CHI") == {"BOS", "CHI"}
    assert pg.matchup_teams(None) == set()
    games = pg.games_from_game_finder(GAME_FINDER)
    assert [g["game_id"] for g in pg.games_for_teams(games, ["chi"])] == ["0022600420"], "codes are matched in any case"
    assert [g["game_id"] for g in pg.games_for_teams(games, ["MIN", "BOS"])] == ["0022600420", "0022600431"]
    assert pg.games_for_teams(games, ["GSW"]) == []
    assert [g["game_id"] for g in pg.games_for_teams(pg.games_from_schedule(SCHEDULE), ["BOS"])] == ["0022600420"]


def test_describe():
    shape = pg.describe_playbyplay(PLAY_BY_PLAY)
    assert shape["actions"] == 4 and shape["shots"] == 2
    assert shape["shots_with_x_and_y"] == 2 and shape["shots_with_distance"] == 2
    assert shape["qualifiers"] == ["defensive", "fastbreak", "pointsinthepaint"]
    box = pg.describe_boxscore(BOX_SCORE)
    assert box["status"] == "Final" and "pointsInThePaint" in box["team_stat_fields"]
    assert box["players_on_home_team"] == 1 and box["player_stat_fields"] == ["minutes", "points"]


def test_save_and_resume():
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder)
        games = pg.games_from_game_finder(GAME_FINDER)
        today = dt.date(2026, 12, 29)

        first = pg.games_to_pull(games, out, "2026-27", today, lookback_days=0)
        assert [g["game_id"] for g in first] == ["0022600431", "0022600420"], "newest first"
        assert first[0]["feeds"] == ["playbyplay", "boxscore"]

        line = pg.save_raw(out, "playbyplay", "2026-27", "0022600420", PLAY_BY_PLAY)
        saved = out / "playbyplay" / "2026-27" / "0022600420.json"
        assert json.loads(saved.read_text(encoding="utf-8")) == PLAY_BY_PLAY, "saved as it came"
        assert line["bytes"] == saved.stat().st_size and len(line["sha256"]) == 64
        assert not list(out.rglob("*.partial"))

        again = pg.games_to_pull(games, out, "2026-27", today, lookback_days=0)
        chicago = [g for g in again if g["game_id"] == "0022600420"][0]
        assert chicago["feeds"] == ["boxscore"], "only the missing feed is pulled"

        pg.save_raw(out, "boxscore", "2026-27", "0022600420", BOX_SCORE)
        assert [g["game_id"] for g in pg.games_to_pull(games, out, "2026-27", today, 0)] == ["0022600431"]
        recent = pg.games_to_pull(games, out, "2026-27", today, lookback_days=3)
        assert [g["game_id"] for g in recent] == ["0022600431", "0022600420"], "lookback pulls saved games again"
        assert recent[1]["feeds"] == ["playbyplay", "boxscore"]


def test_stops_when_the_server_refuses():
    wanted = [{"game_id": f"00226000{n}", "game_date": f"2026-11-{n}", "matchup": "AAA @ BBB", "feeds": ["playbyplay", "boxscore"]} for n in (20, 13, 12, 11, 10)]

    def run(known_game_answers: bool):
        calls = []

        def fake_fetch(feed, game_id):
            calls.append((feed, game_id))
            if game_id == "0022600020" and (known_game_answers or len(calls) <= 2):
                return {"game": {"gameId": game_id}}
            raise pg.Refused(403, "<html>Access Denied</html>")

        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            saved, failed, stopped = pg.run_pull(wanted, Path(folder), "2026-27", 0, False, fake_fetch)
        return saved, failed, stopped, calls

    saved, failed, stopped, calls = run(known_game_answers=True)
    assert saved == 2 and len(failed) == 6, "one game saved, then three games refused"
    assert "0022600010" not in [game for _, game in calls], "the fifth game is never asked for"
    assert calls[-1] == ("boxscore", "0022600020"), "it asks once for a game it already has"
    assert "does not have the older games" in stopped and "2026-11-11" in stopped

    saved, failed, stopped, calls = run(known_game_answers=False)
    assert saved == 2 and "refusing every request" in stopped and "--pause" in stopped
    assert [feed for feed, game in calls].count("playbyplay") == 4, "a refusal is not retried"


if __name__ == "__main__":
    for name, check in sorted(globals().items()):
        if name.startswith("test_") and callable(check):
            check()
            print("ok", name)
