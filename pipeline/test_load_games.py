"""Offline checks for load_games.py, ask.py, on_off.py, resolutions.py and glass.py. No network.

    python pipeline/test_load_games.py

The game below is invented: two made-up teams, fourteen events in one period,
and a box score that agrees with them. Its field names and value types follow the first real pull.
"""

from __future__ import annotations

import contextlib
import copy
import io
import json
import tempfile
from statistics import pstdev as statistics_pstdev
from pathlib import Path

import duckdb

import ask
import glass
import load_games as lg
import on_off
import resolutions

GAME_ID = "0022699001"


def event(number: int, kind: str, team: str | None = None, **more) -> dict:
    base = {
        "actionNumber": number,
        "orderNumber": number * 10000,
        "period": 1,
        "periodType": "REGULAR",
        "clock": "PT11M33.00S",
        "actionType": kind,
        "qualifiers": [],
        "personId": 0,
        "isFieldGoal": 0,
        "scoreHome": "0",
        "scoreAway": "0",
    }
    if team:
        base.update({"teamTricode": team, "teamId": 1 if team == "AAA" else 2})
    base.update(more)
    return base


PLAY_BY_PLAY = {
    "meta": {"version": 1},
    "game": {
        "gameId": GAME_ID,
        "actions": [
            event(1, "period", subType="start", clock="PT12M00.00S"),
            event(2, "2pt", "AAA", subType="Layup", isFieldGoal=1, shotResult="Made", shotDistance=2.0, x=6.1, y=48.2,
                  qualifiers=["pointsinthepaint", "fastbreak"], personId=11, playerNameI="A. One", scoreHome="2"),
            event(3, "3pt", "BBB", subType="Jump Shot", isFieldGoal=1, shotResult="Missed", shotDistance=25.3, x=70.0, y=90.0,
                  personId=21, blockPersonId=11, clock="PT11M10.00S"),
            event(4, "rebound", "AAA", subType="defensive", personId=11, clock="PT11M08.00S"),
            event(5, "3pt", "AAA", subType="Jump Shot", isFieldGoal=1, shotResult="Made", shotDistance=24.0, x=28.0, y=80.5,
                  qualifiers=["fromturnover"], personId=11, scoreHome="5", clock="PT10M50.00S"),
            event(6, "2pt", "BBB", subType="DUNK", isFieldGoal=1, shotResult="Made", shotDistance=0.9, x=94.0, y=50.0,
                  qualifiers=["pointsinthepaint", "2ndchance"], personId=21, scoreHome="5", scoreAway="2", clock="PT10M30.00S"),
            event(7, "foul", "AAA", subType="personal", personId=11, foulDrawnPersonId=21, scoreHome="5", scoreAway="2", clock="PT06M00.00S"),
            event(8, "freethrow", "BBB", subType="1 of 2", shotResult="Missed", qualifiers=["2freethrow", "fastbreak"], personId=21,
                  scoreHome="5", scoreAway="2", clock="PT06M00.00S"),
            event(9, "substitution", "AAA", subType="out", personId=11, clock="PT06M00.00S"),
            event(10, "substitution", "AAA", subType="in", personId=12, clock="PT06M00.00S"),
            event(14, "foul", "AAA", subType="technical", personId=12, clock="PT06M00.00S", orderNumber=105000),
            event(11, "freethrow", "BBB", subType="2 of 2", shotResult="Made", qualifiers=["2freethrow", "fastbreak"], personId=21,
                  scoreHome="5", scoreAway="3", clock="PT06M00.00S"),
            event(12, "heave", "AAA", subType="Jump Shot", shotDistance=55.9, x=45.0, y=50.0, qualifiers=["heave"], personId=12, clock="PT00M00.40S"),
            event(13, "period", subType="end", clock="PT00M00.00S"),
        ],
    },
}


def team(code: str, score: int, stats: dict, players: list[dict]) -> dict:
    return {"teamId": 1 if code == "AAA" else 2, "teamCity": "Test", "teamName": code, "teamTricode": code, "score": score, "statistics": stats, "players": players}


def player(person: int, name: str, minutes: str, points: int, plus_minus: float, starter: str = "0", **more) -> dict:
    return {"personId": person, "name": name, "starter": starter, "played": "1", "status": "ACTIVE",
            "statistics": {"minutes": minutes, "points": points, "plusMinusPoints": plus_minus}, **more}


BOX_SCORE = {
    "meta": {"version": 1},
    "game": {
        "gameId": GAME_ID,
        "gameTimeUTC": "2026-12-30T03:30:00Z",
        "gameEt": "2026-12-29T22:30:00-05:00",
        "gameStatusText": "Final",
        "period": 4,
        "attendance": 18000,
        "arena": {"arenaName": "Test Arena", "arenaCity": "Oak Park", "arenaState": "IL"},
        "homeTeam": team(
            "AAA", 5,
            {"fieldGoalsMade": 2, "fieldGoalsAttempted": 2, "threePointersMade": 1, "threePointersAttempted": 1, "reboundsTotal": 1, "turnoversTotal": 0,
             "pointsInThePaint": 2, "pointsFastBreak": 2, "pointsSecondChance": 0, "pointsFromTurnovers": 3},
            [
                player(11, "Alex One", "PT06M00.00S", 5, 2.0, starter="1", position="G"),
                player(12, "Sam Two", "PT06M00.00S", 0, 0.0),
                {"personId": 13, "name": "Pat Three", "starter": "0", "played": "0", "status": "INACTIVE", "notPlayingReason": "INACTIVE_INJURY",
                 "notPlayingDescription": "Left Ankle; Sprain", "statistics": {"minutes": "PT00M00.00S", "points": 0}},
            ],
        ),
        "awayTeam": team(
            "BBB", 3,
            {"fieldGoalsMade": 1, "fieldGoalsAttempted": 2, "threePointersMade": 0, "threePointersAttempted": 1, "reboundsTotal": 0, "turnoversTotal": 1,
             "pointsInThePaint": 2, "pointsFastBreak": 1, "pointsSecondChance": 2, "pointsFromTurnovers": 0},
            [
                player(21, "Bo Four", "PT12M00.00S", 3, -2.0, starter="1", position="C"),
                player(22, "Cy Five", "PT12M00.00S", 0, -2.0, starter="1"),
            ],
        ),
    },
}


def write_raw(folder: Path, play_by_play: dict | None = PLAY_BY_PLAY, box_score: dict | None = BOX_SCORE) -> Path:
    raw = folder / "raw"
    for feed, payload in (("playbyplay", play_by_play), ("boxscore", box_score)):
        if payload is None:
            continue
        path = raw / feed / "2026-27" / f"{GAME_ID}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
    (raw / "manifest.jsonl").write_text(
        json.dumps({"game_id": GAME_ID, "feed": "playbyplay", "season": "2026-27", "fetched_at": "2026-12-30T16:29:04+00:00", "bytes": 10, "sha256": "0" * 64, "path": "x"}) + "\n",
        encoding="utf-8",
    )
    return raw


def query(db: Path, sql: str) -> list[tuple]:
    con = duckdb.connect(str(db), read_only=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def test_build_tables():
    with tempfile.TemporaryDirectory() as folder:
        db = Path(folder) / "warehouse.duckdb"
        counts = lg.build(write_raw(Path(folder)), db)
        assert (counts["games"], counts["team_game"], counts["player_game"], counts["events"], counts["shots"]) == (1, 2, 5, 14, 4)
        assert counts["checks"] == 12 and counts["checks_ok"] == 12 and not counts["mismatches"] and not counts["duplicates"]
        assert not list(Path(folder).glob("*.building*")), "the build file is renamed into place"

        game = query(db, "SELECT season, CAST(game_date AS VARCHAR), home_team, away_team, home_points, away_points, periods, arena FROM games")[0]
        assert game == ("2026-27", "2026-12-29", "AAA", "BBB", 5, 3, 4, "Test Arena"), "the game is dated in Eastern time"

        home = query(db, "SELECT opponent, is_home, won, points, opponent_points, paint_points, fastbreak_points, points_off_turnovers FROM team_game WHERE team = 'AAA'")[0]
        assert home == ("BBB", True, True, 5, 3, 2, 2, 3)

        players = query(db, "SELECT person_id, starter, played, minutes, seconds_played, points, plus_minus, not_playing_reason FROM player_game ORDER BY person_id")
        assert players[0] == (11, True, True, 6.0, 360, 5, 2, None)
        assert players[2] == (13, False, False, 0.0, 0, 0, None, "INACTIVE_INJURY"), "a player who sat out is kept, with the reason"

        layup = query(db, "SELECT team, defending_team, made, points, in_paint, fastbreak, shot_distance, seconds_left_in_period FROM events WHERE action_number = 2")[0]
        assert layup == ("AAA", "BBB", True, 2, True, True, 2.0, 693.0)
        assert query(db, "SELECT block_person_id FROM shots WHERE action_number = 3")[0] == (11,)
        heave = query(db, "SELECT is_field_goal, made, points FROM events WHERE action_type = 'heave'")[0]
        assert heave == (False, None, 0), "a heave is not a field-goal attempt"
        assert query(db, "SELECT person_id, team FROM events WHERE action_number = 1")[0] == (None, None), "events with no player or team are empty, not 0"
        assert query(db, "SELECT count(*), sum(points) FROM shots WHERE defending_team = 'BBB'")[0] == (2, 5)

        stints = query(db, "SELECT person_id, from_seconds_left, to_seconds_left, seconds, started_period, inferred FROM stints ORDER BY person_id")
        assert stints == [
            (11, 720.0, 360.0, 360.0, True, False),
            (12, 360.0, 0.0, 360.0, False, False),
            (21, 720.0, 0.0, 720.0, True, False),
            (22, 720.0, 0.0, 720.0, True, True),
        ], "starters are worked out from play, and a player with no events is added from the box score minutes"
        orders = query(db, "SELECT action_number, order_number = lineup_order_number FROM events WHERE action_type = 'freethrow' ORDER BY 1")
        assert orders == [(8, False), (11, False)], "free throws are placed at the foul"
        assert query(db, "SELECT lineup_order_number FROM events WHERE action_number = 11")[0] == (70000,), "at the personal foul, not the technical after it"
        checked = query(db, "SELECT person_id, stint_seconds, stint_plus_minus, time_ok, plus_minus_ok FROM player_checks ORDER BY person_id")
        assert checked == [(11, 360, 2, True, True), (12, 360, 0, True, True), (21, 720, -2, True, True), (22, 720, -2, True, True)], \
            "the free throw made after the substitution counts against the player who was on the floor at the foul"
        assert (counts["stints"], counts["player_checks"], counts["time_ok"], counts["plus_minus_ok"]) == (4, 4, 4, 4)
        assert query(db, "SELECT fetched_at FROM pulls")[0] == ("2026-12-30T16:29:04+00:00",)
        assert query(db, "SELECT comment FROM duckdb_tables() WHERE table_name = 'events'")[0][0].startswith("One row per play-by-play event")


def test_substitution_logged_after_the_play():
    events = [
        (1, 1, 720.0, "period", "start", None, None, None, None, None),
        (2, 1, 373.0, "jumpball", "recovered", 31, None, None, None, None),
        (3, 1, 373.0, "substitution", "in", 31, None, None, None, None),
        (4, 1, 124.0, "substitution", "out", 31, None, None, None, None),
        (5, 1, 100.0, "foul", "technical", 31, None, None, None, None),
        (6, 1, 0.0, "period", "end", None, None, None, None, None),
    ]
    stints = lg.stints_for_game("g", events, {31: ("CCC", 249)})
    assert [(s["from_seconds_left"], s["to_seconds_left"], s["seconds"], s["started_period"]) for s in stints] == [(373.0, 124.0, 249.0, False)], \
        "a play logged just before the player's own substitution does not make him a starter, and a technical from the bench does not put him on the floor"


def test_technical_free_throw_goes_to_the_technical_foul():
    with tempfile.TemporaryDirectory() as folder:
        plays = copy.deepcopy(PLAY_BY_PLAY)
        plays["game"]["actions"].append(
            event(15, "freethrow", "BBB", subType="1 of 1", descriptor="technical", shotResult="Missed", personId=21, clock="PT06M00.00S", orderNumber=107000)
        )
        db = Path(folder) / "w.duckdb"
        lg.build(write_raw(Path(folder), play_by_play=plays), db)
        placed = query(db, "SELECT action_number, lineup_order_number FROM events WHERE action_type = 'freethrow' ORDER BY order_number")
        assert placed == [(8, 70000), (15, 105000), (11, 70000)], "the technical free throw sits at the technical foul; the others at the personal foul"


def test_checks_catch_a_difference():
    with tempfile.TemporaryDirectory() as folder:
        wrong = copy.deepcopy(BOX_SCORE)
        wrong["game"]["homeTeam"]["statistics"]["pointsInThePaint"] = 4
        counts = lg.build(write_raw(Path(folder), box_score=wrong), Path(folder) / "w.duckdb")
        assert counts["checks_ok"] == 11
        assert counts["mismatches"] == [(GAME_ID, "AAA", "points in the paint", 2, 4)]


def test_rebuild_and_missing_feed():
    with tempfile.TemporaryDirectory() as folder:
        db = Path(folder) / "w.duckdb"
        raw = write_raw(Path(folder))
        first = lg.build(raw, db)
        again = lg.build(raw, db)
        assert first["events"] == again["events"] == 14, "building twice does not double the rows"
    with tempfile.TemporaryDirectory() as folder:
        counts = lg.build(write_raw(Path(folder), play_by_play=None), Path(folder) / "w.duckdb")
        assert (counts["games"], counts["events"], counts["checks"], counts["games_with_events"]) == (1, 0, 0, 0)
        assert (counts["stints"], counts["player_checks"]) == (0, 0)
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / "raw").mkdir()
        try:
            lg.build(Path(folder) / "raw", Path(folder) / "w.duckdb")
        except SystemExit as stop:
            assert "Nothing to load" in str(stop)
        else:
            raise AssertionError("an empty raw folder should stop with a message")


def test_on_off():
    with tempfile.TemporaryDirectory() as folder:
        db = Path(folder) / "w.duckdb"
        lg.build(write_raw(Path(folder)), db)
        result = on_off.compute(db, [(11, "AAA")])
        assert (result["from"], result["through"]) == ("2026-12-29", "2026-12-29")
        assert result["league"] == {"games": 1, "rim_att": 2, "rim_made": 2, "rim_pct": 100.0}
        player = result["players"][0]
        assert (player["player"], player["team_games"], player["played"], player["games_matching_box_score"]) == ("Alex One", 1, 1, 1)
        assert (player["minutes_on"], player["minutes_off"]) == (6, 42), "off covers every team minute without him"
        assert player["on"]["opp_rim_made"] == 1 and player["on"]["opp_rim_att"] == 1 and player["on"]["opp_rim_pct"] == 100.0
        assert player["on"]["team_paint_per48"] == 16.0, "2 paint points in 6 minutes"
        assert player["on"]["opp_points_per48"] == 24.0, "the free throw after his substitution still counts against him"
        assert player["off"]["opp_rim_att"] == 0 and player["off"]["opp_rim_pct"] is None and player["off"]["opp_points_per48"] == 0.0
        assert on_off.compute(db, [(11, "AAA")], games=0)["players"][0]["team_games"] == 0


def test_resolutions():
    with tempfile.TemporaryDirectory() as folder:
        db = Path(folder) / "w.duckdb"
        lg.build(write_raw(Path(folder)), db)
        result = resolutions.compute(db)
        assert (result["from"], result["through"], result["games"]) == ("2026-12-29", "2026-12-29", 1)
        assert result["teams"] == [
            {"team": "AAA", "name": "AAA", "games": 1, "metric": "opp_second", "value": 2.0, "rank": 2, "league": 1.0, "z": 1.0},
            {"team": "BBB", "name": "BBB", "games": 1, "metric": "opp_fastbreak", "value": 2.0, "rank": 2, "league": 1.5, "z": 1.0},
        ], "AAA gave up the second-chance basket; BBB is behind in four stats by the same gap, and the first in the list wins"
        assert result["skipped"] == ["opp_rim_pct", "opp_fta", "ft_pct", "paint", "assisted_pct"], \
            "a stat is left out when a team has no number for it or both teams have the same one"
        assert resolutions.differences(result, resolutions.compute(db)) == []
        changed = copy.deepcopy(result)
        changed["teams"][0]["value"] = 9.9
        assert len(resolutions.differences(changed, result)) == 1 and resolutions.differences(changed, result)[0].startswith("AAA:")
        assert resolutions.compute(db, first="2027-01-01")["teams"] == [], "no games in the window, no teams"
        assert [resolutions.ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 22, 23, 30)] == \
            ["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd", "23rd", "30th"]


def test_resolutions_picks_the_biggest_gap():
    names = {"A": "Alpha"}
    teams = [
        {"team": code, "games": 10, "opp_rim_pct": rim, "opp_fastbreak": 12.0, "opp_second": 14.0, "opp_fta": 22.0, "turnovers": turnovers,
         "ft_pct": ft, "three_pct": 36.0, "fastbreak": 13.0, "paint": 46.0, "assisted_pct": 60.0}
        for code, rim, turnovers, ft in (("A", 70.0, 14.0, 60.0), ("B", 64.0, 18.0, 78.0), ("C", 64.0, 14.0, 78.0), ("D", 66.0, 14.0, 80.0))
    ]
    picked, skipped = resolutions.pick(teams, names)
    by_team = {row["team"]: row for row in picked}
    assert by_team["A"]["metric"] == "ft_pct" and by_team["A"]["name"] == "Alpha", "a low free-throw percentage is the wrong side; A is further from the pack there than at the rim"
    assert (by_team["A"]["value"], by_team["A"]["rank"], by_team["A"]["league"]) == (60.0, 4, 74.0)
    assert (by_team["B"]["metric"], by_team["B"]["rank"]) == ("turnovers", 4), "a high turnover count is the wrong side"
    assert (by_team["D"]["metric"], by_team["D"]["rank"]) == ("opp_rim_pct", 3), "two teams allow less at the rim and one allows more"
    assert (by_team["C"]["metric"], by_team["C"]["rank"], by_team["C"]["z"]) == ("ft_pct", 2, -0.49), \
        "C is on the good side of every average, so its resolution is only the stat where it is least ahead"
    assert (by_team["B"]["z"], by_team["A"]["z"], by_team["D"]["z"]) == (1.73, 1.72, 0.0)
    assert [row["team"] for row in picked] == ["B", "A", "D", "C"], "the biggest gap comes first"
    assert skipped == ["opp_fastbreak", "opp_second", "opp_fta", "three_pct", "fastbreak", "paint", "assisted_pct"]


def play(team: str | None, kind: str, sub: str | None = None, made: bool = False, points: int = 0, fastbreak: bool = False, no_person: bool = False) -> glass.Play:
    return glass.Play(team, kind, sub, made, points, fastbreak, no_person)


def test_glass_second_chances():
    miss, board, team_board = (lambda t: play(t, "2pt")), (lambda t: play(t, "rebound", "offensive")), (lambda t: play(t, "rebound", "offensive", no_person=True))
    sequence = [
        miss("A"), board("A"), play("A", "2pt", made=True, points=2),                                   # one board, two points
        miss("B"), board("B"), miss("B"), board("B"), play("B", "3pt", made=True, points=3),             # two boards in one possession...
        play("B", "freethrow", "1 of 1", made=True, points=1),                                            # ...and the free throw after the basket counts
        miss("A"), team_board("A"), play("A", "2pt", made=True, points=2),                                # a rebound credited to the team is not counted
        miss("B"), board("B"), play("B", "turnover"),                                                     # a board that came to nothing
        miss("A"), board("A"), play("A", "freethrow", "1 of 2", made=True, points=1), play("A", "freethrow", "2 of 2"),
        board("A"), miss("A"), play("B", "rebound", "defensive"),                                         # a missed last free throw, rebounded, keeps it alive
        play("B", "2pt", made=True, points=2),                                                            # the other team's basket is not a second chance
    ]
    assert glass.second_chances(sequence) == (4, 6, 7), "four possessions kept alive, six boards, seven points"
    assert glass.second_chances([miss("A"), board("A"), play(None, "period", "end"), play("A", "2pt", made=True, points=2)]) == (1, 1, 0), "the period ends it"
    assert [glass.final_free_throw(s) for s in ("1 of 2", "2 of 2", "1 of 1", "2 of 3", "3 of 3", None)] == [False, True, True, False, True, False]


def test_glass_run_outs():
    other = {"A": "B", "B": "A"}
    miss, board = (lambda t: play(t, "3pt")), (lambda t: play(t, "rebound", "defensive"))
    sequence = [
        miss("A"), board("B"), play("B", "2pt", made=True, points=2, fastbreak=True),                     # a run-out that scored
        miss("B"), board("A"), play("A", "3pt"),                                                           # the next shot was not a fast break
        miss("A"), board("B"), play("B", "timeout"), play("B", "2pt", made=True, points=2, fastbreak=True),  # a timeout ends the look
        miss("A"), play("B", "rebound", "defensive", no_person=True), play("B", "2pt", made=True, points=2, fastbreak=True),  # team rebound: the ball was dead
        miss("A"), board("B"), play("B", "freethrow", "1 of 2", made=True, points=1, fastbreak=True), play("B", "freethrow", "2 of 2", fastbreak=True),
        miss("A"), board("B"), play("B", "2pt", made=True, points=2, fastbreak=True), play("B", "freethrow", "1 of 1", made=True, points=1, fastbreak=True),
        miss("B"), board("A"), play("A", "turnover"), play("A", "2pt", made=True, points=2, fastbreak=True),
    ]
    found = glass.run_outs(sequence, other)
    assert found["A"] == [4, 3, 6], "A lost four rebounds to a player; three became fast-break chances worth six points"
    assert found["B"] == [2, 0, 0], "B lost two; neither became a fast-break chance"


def test_glass_who_won():
    def side(won, shooting, glass_share, turnovers, free_throws, extra, count):
        return {"won": won, "m": {"shooting": shooting, "glass": glass_share, "turnovers": turnovers, "free_throws": free_throws, "extra": extra, "count": count}}
    games = {
        "one": [side(True, 0.55, 0.30, 0.10, 0.20, 3, 12), side(False, 0.50, 0.25, 0.15, 0.25, 1, 14)],
        "two": [side(False, 0.48, 0.35, 0.12, 0.20, 5, 15), side(True, 0.56, 0.20, 0.12, 0.20, 0, 9)],
        "no box score": [side(True, 0.5, 0.3, 0.1, 0.2, 1, 10) | {"m": {}}, side(False, 0.4, 0.2, 0.1, 0.2, 0, 9)],
    }
    table = {row["key"]: (row["won"], row["of"]) for row in glass.who_won(games)}
    assert table == {"shooting": (2, 2), "free_throws": (0, 1), "turnovers": (1, 1), "glass": (1, 2), "extra": (1, 2), "count": (0, 2)}, \
        "a lower turnover rate is the better one; equal numbers and missing box scores are left out"


def test_glass_weights():
    assert [round(x, 6) for x in glass.solve([[2.0, 1.0], [1.0, 3.0]], [3.0, 5.0])] == [0.8, 1.4]
    games, edges = {}, []
    for i in range(40):
        e = [((i * 7) % 11 - 5) / 100, ((i * 3) % 7 - 3) / 100, ((i * 5) % 13 - 6) / 100, ((i * 2) % 5 - 2) / 100]
        edges.append(e)
        home = {"is_home": True, "margin": 200 * e[0] - 100 * e[1] + 50 * e[2] + 20 * e[3], "m": dict(zip(("shooting", "turnovers", "glass", "free_throws"), e))}
        away = {"is_home": False, "margin": -home["margin"], "m": dict.fromkeys(("shooting", "turnovers", "glass", "free_throws"), 0.0)}
        games[str(i)] = [away, home]
    fitted = glass.weights(games)
    spread = [statistics_pstdev(column) for column in zip(*edges)]
    assert fitted["games"] == 40 and fitted["r2"] == 1.0
    assert fitted["points_per_edge"] == {"shooting": round(200 * spread[0], 1), "turnovers": round(100 * spread[1], 1), "glass": round(50 * spread[2], 1), "free_throws": round(20 * spread[3], 1)}, \
        "the fit recovers the points that go with one standard deviation of each edge"
    assert glass.weights({k: games[k] for k in list(games)[:10]}) is None, "too few games to fit"


def test_glass_on_the_invented_game():
    with tempfile.TemporaryDirectory() as folder:
        db = Path(folder) / "w.duckdb"
        lg.build(write_raw(Path(folder)), db)
        result = glass.compute(db)
        assert (result["from"], result["through"], result["games"]) == ("2026-12-29", "2026-12-29", 1)
        assert "league" not in result and "note" in result, "the invented box score has no offensive rebounds, so nothing is reported"
        assert glass.compute(db, first="2027-01-01")["games"] == 0
    assert glass.differences({"a": 1, "b": [{"c": 2.0}]}, {"a": 1, "b": [{"c": 2.0}]}) == []
    assert glass.differences({"a": 1, "b": [{"c": 2.0}]}, {"a": 1, "b": [{"c": 2.5}]}) == ["b[0].c: saved 2.0, now 2.5"]


def run_ask(*arguments: str) -> tuple[int, str]:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = ask.main(list(arguments))
    return code, out.getvalue()


def test_ask():
    with tempfile.TemporaryDirectory() as folder:
        db = Path(folder) / "w.duckdb"
        lg.build(write_raw(Path(folder)), db)

        code, text = run_ask("--db", str(db), "SELECT team, sum(points) AS points FROM events WHERE team IS NOT NULL GROUP BY team ORDER BY team")
        assert code == 0 and "AAA" in text and "(2 rows)" in text
        assert text.splitlines()[2].split() == ["AAA", "5"]

        code, text = run_ask("--db", str(db), "--tables")
        assert code == 0 and "events (table, 14 rows)" in text and "shots (view, 4 rows)" in text and "Distance of the shot" in text

        code, text = run_ask("--db", str(db), "DROP TABLE events")
        assert code == 1 and "did not run" in text, "the connection is read-only"
        assert query(db, "SELECT count(*) FROM events")[0][0] == 14

        code, text = run_ask("--db", str(Path(folder) / "missing.duckdb"), "SELECT 1")
        assert code == 1 and "load_games.py" in text


if __name__ == "__main__":
    for name, check in sorted(globals().items()):
        if name.startswith("test_") and callable(check):
            check()
            print("ok", name)
