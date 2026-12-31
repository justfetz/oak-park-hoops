"""Offline checks for pull_shots.py. No network.

    python pipeline/test_pull_shots.py
"""

from __future__ import annotations

import contextlib
import datetime as dt
import io
import tempfile
from pathlib import Path

import pull_games as pg
import pull_shots as ps

HEADERS = ["GAME_ID", "SHOT_TYPE", "SHOT_MADE_FLAG", "LOC_X", "LOC_Y", "SHOT_DISTANCE"]


def chart(rows: list[list]) -> dict:
    return {"resultSets": [{"name": "Shot_Chart_Detail", "headers": HEADERS, "rowSet": rows}, {"name": "LeagueAverages", "headers": [], "rowSet": []}]}


SEASON = chart([
    ["0020900001", "3PT Field Goal", 1, -220, 80, 23],
    ["0020900001", "3PT Field Goal", 0, 10, 262, 26],
    ["0020900002", "2PT Field Goal", 1, 5, 12, 1],
])


def test_seasons_and_summary():
    assert ps.seasons_between(2009, dt.date(2010, 12, 1)) == ["2009-10", "2010-11"]
    assert ps.seasons_between(2026, dt.date(2026, 12, 30)) == ["2026-27"]
    assert ps.seasons_between(1996, dt.date(2026, 12, 30), 1998) == ["1996-97", "1997-98", "1998-99"], "a retired player's seasons stop where he did"
    career = {"resultSets": [{"name": "SeasonTotalsRegularSeason", "headers": ["SEASON_ID", "FTA"], "rowSet": [["1996-97", 479]]}]}
    assert ps.career_rows(career) == [{"SEASON_ID": "1996-97", "FTA": 479}] and ps.career_rows(career, "SeasonTotalsPostSeason") == []
    assert ps.summarize(SEASON) == {"shots": 3, "made": 2, "threes": 2, "threes_made": 1, "with_location": 3, "games": 2}
    assert ps.summarize(chart([])) == {"shots": 0, "made": 0, "threes": 0, "threes_made": 0, "with_location": 0, "games": 0}


def test_run_skips_saved_seasons_and_stops_when_refused():
    with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
        out = Path(folder)
        calls = []

        def fake(person, season, season_type):
            calls.append((season, season_type))
            return SEASON if season_type == "Regular Season" else chart([])

        table, stopped = ps.run(201939, ["2009-10", "2010-11"], out, 0, "2010-11", fake)
        assert stopped is None and len(calls) == 4
        assert table[0] == ("2009-10", "playoffs", 0, 0, 0, 0, 0, 0) and table[1] == ("2009-10", "regular", 2, 3, 2, 2, 1, 3)
        assert (out / "shots" / "201939" / "2010-11_regular.json").exists()

        calls.clear()
        ps.run(201939, ["2009-10", "2010-11"], out, 0, "2010-11", fake)
        assert calls == [("2010-11", "Regular Season"), ("2010-11", "Playoffs")], "only the current season is pulled again"

        def refuse(person, season, season_type):
            calls.append((season, season_type))
            raise pg.Refused(403, "Access Denied")

        calls.clear()
        table, stopped = ps.run(201939, ["2008-09", "2007-08", "2006-07"], out, 0, "2010-11", refuse)
        assert len(calls) == 2 and "refused two requests in a row" in stopped, "it stops instead of asking for every season"
        assert len(table) == 4, "what was saved earlier is still reported"


def test_build_threes():
    import json
    import build_threes as bt

    headers = ["GAME_ID", "GAME_EVENT_ID", "PLAYER_NAME", "TEAM_ID", "PERIOD", "MINUTES_REMAINING", "SECONDS_REMAINING", "SHOT_TYPE", "SHOT_DISTANCE", "LOC_X", "LOC_Y", "SHOT_MADE_FLAG", "GAME_DATE", "HTM", "VTM"]
    rows = [
        ["0020900002", 9, "Test Player", 7, 1, 5, 0, "3PT Field Goal", 25, 10, 250, 1, "20091101", "AAA", "NJN"],
        ["0020900001", 30, "Test Player", 7, 2, 1, 0, "3PT Field Goal", 24, None, None, 0, "20091030", "BBB", "AAA"],
        ["0020900001", 12, "Test Player", 7, 1, 11, 30, "3PT Field Goal", 26, -76, 250, 1, "20091030", "BBB", "AAA"],
        ["0020900001", 40, "Test Player", 7, 3, 2, 0, "2PT Field Goal", 2, 0, 10, 1, "20091030", "BBB", "AAA"],
    ]
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "shots" / "7" / "2009-10_regular.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"resultSets": [{"name": "Shot_Chart_Detail", "headers": headers, "rowSet": rows}]}), encoding="utf-8")
        data = bt.build(Path(folder), 7)
    assert data["teams"] == ["BBB", "BKN"], "the opponent is the other team, and New Jersey counts as Brooklyn"
    assert data["shots"]["d"] == [0, 0, 2] and data["shots"]["x"] == [-76, 9999, 10], "in the order taken; a shot with no location is kept"
    assert data["shots"]["f"] == [1, 0, 5], "made away, missed away, made at home"
    assert data["totals"]["regular"] == {"made": 2, "taken": 3} and data["regular_season_marks"] == [{"n": 1, "i": 0}]
    assert (data["first_day"], data["through"]) == ("2009-10-30", "2009-11-01")
    assert data["career"] is None

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "shots" / "7" / "2009-10_regular.json"
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"resultSets": [{"name": "Shot_Chart_Detail", "headers": headers, "rowSet": rows}]}), encoding="utf-8")
        totals = ["SEASON_ID", "TEAM_ABBREVIATION", "GP", "FGM", "FGA", "FTM", "FTA", "PTS"]
        (path.parent / "career.json").write_text(json.dumps({"resultSets": [{"name": "SeasonTotalsRegularSeason", "headers": totals, "rowSet": [
            ["2007-08", "MIA", 33, 191, 329, 88, 178, 470], ["2007-08", "PHX", 28, 140, 229, 82, 160, 362], ["2007-08", "TOT", 61, 331, 558, 170, 338, 832]]}]}), encoding="utf-8")
        everything = bt.build(Path(folder), 7, threes_only=False)
    assert len(everything["shots"]["d"]) == 4, "with all shots the two-pointer is kept"
    assert everything["career"]["regular"] == [{"season": "2007-08", "team": "MIA/PHX", "gp": 61, "fgm": 331, "fga": 558, "ftm": 170, "fta": 338, "pts": 832}], "a traded season is counted once"
    assert everything["career"]["playoffs"] == []


if __name__ == "__main__":
    for name, check in sorted(globals().items()):
        if name.startswith("test_") and callable(check):
            check()
            print("ok", name)
