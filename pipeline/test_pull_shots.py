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


if __name__ == "__main__":
    for name, check in sorted(globals().items()):
        if name.startswith("test_") and callable(check):
            check()
            print("ok", name)
