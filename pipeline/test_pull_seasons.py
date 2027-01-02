"""Offline checks for pull_seasons.py and the whole-season mode of glass.py. No network.

    python pipeline/test_pull_seasons.py
"""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
from pathlib import Path

import glass
import pull_games as pg
import pull_seasons as ps

HEADERS = ["GAME_ID", "GAME_DATE", "TEAM_ABBREVIATION", "MATCHUP", "WL", "FGM", "FGA", "FG3M", "FG3A", "FTM", "FTA", "OREB", "DREB", "TOV", "PF", "PTS"]


def log(rows: list[list]) -> dict:
    return {"resultSets": [{"name": "LeagueGameLog", "headers": HEADERS, "rowSet": rows}]}


SEASON = log([
    ["0022600001", "2026-10-20", "AAA", "AAA vs. BBB", "W", 40, 80, 10, 30, 15, 20, 8, 32, 12, 18, 105],
    ["0022600001", "2026-10-20", "BBB", "BBB @ AAA", "L", 38, 90, 8, 28, 10, 14, 14, 30, 10, 20, 94],
    ["0022600002", "2026-10-21", "BBB", "BBB @ AAA", "W", 42, 84, 12, 33, 12, 15, 10, 35, 11, 17, 108],
    ["0022600002", "2026-10-21", "AAA", "AAA vs. BBB", "L", 37, 86, 9, 31, 14, 18, 10, 30, 15, 19, 97],
    ["0022600003", "2026-10-22", "AAA", "AAA vs. BBB", None, 20, 41, 5, 15, 6, 8, 4, 15, 6, 9, 51],
    ["0022600003", "2026-10-22", "BBB", "BBB @ AAA", None, 19, 44, 4, 14, 5, 7, 6, 14, 5, 10, 47],
])


def test_summary():
    assert ps.summarize(SEASON) == {"team_games": 6, "games": 3, "first": "2026-10-20", "last": "2026-10-22", "unfinished": 2}
    assert ps.summarize(log([])) == {"team_games": 0, "games": 0, "first": None, "last": None, "unfinished": 0}
    assert ps.game_rows({"resultSets": [{"name": "Other", "headers": ["A"], "rowSet": [[1]]}]}) == []


def test_run_skips_saved_seasons_and_stops_when_refused():
    with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
        out = Path(folder)
        calls = []

        def fake(season):
            calls.append(season)
            return SEASON if season != "2024-25" else log([])

        table, stopped = ps.run(["2024-25", "2025-26", "2026-27"], out, 0, "2026-27", fake)
        assert stopped is None and calls == ["2024-25", "2025-26", "2026-27"]
        assert [row[0] for row in table] == ["2025-26", "2026-27"], "a reply with no games in it is not saved"
        assert table[0] == ("2025-26", 3, 6, "2026-10-20", "2026-10-22", 2)
        assert json.loads((out / "gamelog" / "regular" / "2026-27.json").read_text(encoding="utf-8")) == SEASON

        calls.clear()
        ps.run(["2025-26", "2026-27"], out, 0, "2026-27", fake)
        assert calls == ["2026-27"], "only the current season is pulled again"

        def refuse(season):
            calls.append(season)
            raise pg.Refused(403, "<html>Access Denied</html>")

        calls.clear()
        table, stopped = ps.run(["2021-22", "2022-23", "2023-24"], out, 0, "2026-27", refuse)
        assert stopped and "refused two requests in a row" in stopped and {c for c in calls} == {"2021-22", "2022-23"}, "it stops instead of asking for every season"
        assert [row[0] for row in table] == ["2025-26", "2026-27"], "what was saved before is kept"


def test_whole_season_result():
    games = glass.season_games(SEASON)
    assert sorted(games) == ["0022600001", "0022600002"], "the game that is not final is left out"
    first = {row["team"]: row for row in games["0022600001"]}
    assert first["AAA"]["is_home"] and not first["BBB"]["is_home"] and first["AAA"]["won"] and first["AAA"]["margin"] == 11
    assert round(first["AAA"]["m"]["shooting"], 4) == 0.5625 and round(first["BBB"]["m"]["glass"], 4) == round(14 / 46, 4) and first["BBB"]["m"]["extra"] == 16

    result = glass.season_result(games, with_teams=True)
    assert (result["games"], result["from"], result["through"]) == (2, "2026-10-20", "2026-10-21")
    assert {row["key"]: (row["won"], row["of"]) for row in result["decides"]["factors"]} == {
        "shooting": (2, 2), "free_throws": (1, 2), "turnovers": (1, 2), "glass": (1, 2), "extra": (1, 2), "count": (0, 1),
    }, "in the first game the loser led every possession stat; in the second the offensive rebounds were level"
    assert result["decides"]["same_team_won_both"] == {"won": 1, "of": 1} and result["decides"]["split"] == {"glass_won": 0, "of": 1, "shooting_won": 1}
    assert result["decides"]["winners"] == {"missed_shots_per_game": 41.0, "offensive_rebounds_per_game": 9.0}
    assert result["decides"]["losers"] == {"missed_shots_per_game": 50.5, "offensive_rebounds_per_game": 12.0}
    assert result["decides"]["weights"] is None, "two games are too few to fit"
    assert result["league"] == {"team_games": 4, "offensive_rebounds_per_game": 10.5, "share_pct": 24.9, "points_per_possession": 1.08, "three_attempts_per_game": 30.5, "fouls_per_game": 18.5}
    assert result["teams"] == [
        {"team": "BBB", "name": "BBB", "rank": 1, "share_pct": 27.9, "offensive_rebounds_per_game": 12.0, "wins": 1, "losses": 1, "margin": 0.0},
        {"team": "AAA", "name": "AAA", "rank": 2, "share_pct": 21.7, "offensive_rebounds_per_game": 9.0, "wins": 1, "losses": 1, "margin": 0.0},
    ]
    assert glass.season_result({}) == {"games": 0}


def test_seasons_mode():
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder)
        with contextlib.redirect_stdout(io.StringIO()):
            ps.run(["2025-26", "2026-27"], out, 0, "2026-27", lambda season: SEASON)
        found = glass.seasons(out)["seasons"]
        assert [s["season"] for s in found] == ["2025-26", "2026-27"] and "teams" in found[1] and "teams" not in found[0], "only the newest season lists its teams"
        saved = out / "derived" / "glass_seasons.json"
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            assert glass.main(["--seasons", "--raw", str(out), "--save", str(saved)]) == 0
        assert json.loads(saved.read_text(encoding="utf-8")) == {"seasons": found} and "2026-27" in printed.getvalue() and "0-1" in printed.getvalue()
        with contextlib.redirect_stdout(io.StringIO()) as printed:
            assert glass.main(["--seasons", "--raw", str(out / "nothing here")]) == 1
        assert "pull_seasons.py" in printed.getvalue()


if __name__ == "__main__":
    for name, test in sorted(globals().items()):
        if name.startswith("test_") and callable(test):
            test()
            print("ok", name)
