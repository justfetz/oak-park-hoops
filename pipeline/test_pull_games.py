"""Offline checks for pull_games.py. No network.

    python pipeline/test_pull_games.py

The sample responses below are small stand-ins written from the nba_api
documentation. Replace them with trimmed real responses after the first pull.
"""

from __future__ import annotations

import datetime as dt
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


if __name__ == "__main__":
    for name, check in sorted(globals().items()):
        if name.startswith("test_") and callable(check):
            check()
            print("ok", name)
