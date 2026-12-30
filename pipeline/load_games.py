"""Build the local warehouse from the raw game files.

Reads every file under data/raw/ and rebuilds data/warehouse.duckdb from scratch.
DuckDB is a free, open-source database that lives in that one file. No network is
used and nothing leaves this computer.

    python pipeline/load_games.py                 rebuild the warehouse
    python pipeline/ask.py --tables               see what is in it
    python pipeline/ask.py "SELECT ..."           ask it a question

Tables
    games         one row per game
    team_game     one row per team per game, from the box score
    player_game   one row per player per game, from the box score
    events        one row per play-by-play event
    shots         view: the field-goal attempts in events
    stints        one row per stretch a player spent on the floor, rebuilt from substitutions
    pulls         one row per raw file saved, from the pull manifest
    checks        team totals rebuilt from events, compared with the box score
    player_checks each player's floor time and plus-minus rebuilt from stints, compared with the box score
    load_info     one row describing this build

Rebuilding from the raw files every time means a game pulled again (a stat
correction) replaces its old rows, and the load can be run again at any point.

Requires Python 3.10+ and duckdb.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
import tempfile
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent

# The shape of the two NBA feeds, limited to the fields the tables use. A field the
# feed leaves out of an event comes through as NULL. Counts are read as DOUBLE and
# cast afterwards, so a value written as 12.0 loads the same as 12.
ACTION = """STRUCT(
    actionNumber BIGINT, orderNumber BIGINT, period BIGINT, periodType VARCHAR, clock VARCHAR, timeActual VARCHAR,
    teamId BIGINT, teamTricode VARCHAR, actionType VARCHAR, subType VARCHAR, descriptor VARCHAR, qualifiers VARCHAR[],
    personId BIGINT, playerNameI VARCHAR, description VARCHAR,
    isFieldGoal DOUBLE, shotResult VARCHAR, shotDistance DOUBLE, x DOUBLE, y DOUBLE, xLegacy DOUBLE, yLegacy DOUBLE,
    scoreHome VARCHAR, scoreAway VARCHAR, possession BIGINT,
    assistPersonId BIGINT, blockPersonId BIGINT, stealPersonId BIGINT, foulDrawnPersonId BIGINT
)"""
PLAY_BY_PLAY = f"STRUCT(gameId VARCHAR, actions {ACTION}[])"

TEAM_STATS = """STRUCT(
    fieldGoalsMade DOUBLE, fieldGoalsAttempted DOUBLE, threePointersMade DOUBLE, threePointersAttempted DOUBLE,
    freeThrowsMade DOUBLE, freeThrowsAttempted DOUBLE, reboundsOffensive DOUBLE, reboundsDefensive DOUBLE,
    reboundsTotal DOUBLE, assists DOUBLE, steals DOUBLE, blocks DOUBLE, turnoversTotal DOUBLE, foulsPersonal DOUBLE,
    pointsInThePaint DOUBLE, pointsFastBreak DOUBLE, pointsSecondChance DOUBLE, pointsFromTurnovers DOUBLE,
    benchPoints DOUBLE
)"""
PLAYER_STATS = """STRUCT(
    minutes VARCHAR, points DOUBLE, fieldGoalsMade DOUBLE, fieldGoalsAttempted DOUBLE, threePointersMade DOUBLE,
    threePointersAttempted DOUBLE, freeThrowsMade DOUBLE, freeThrowsAttempted DOUBLE, reboundsOffensive DOUBLE,
    reboundsDefensive DOUBLE, reboundsTotal DOUBLE, assists DOUBLE, steals DOUBLE, blocks DOUBLE, turnovers DOUBLE,
    foulsPersonal DOUBLE, plusMinusPoints DOUBLE, pointsInThePaint DOUBLE, pointsFastBreak DOUBLE
)"""
PLAYER = f"""STRUCT(
    personId BIGINT, name VARCHAR, position VARCHAR, starter VARCHAR, played VARCHAR, status VARCHAR,
    notPlayingReason VARCHAR, notPlayingDescription VARCHAR, statistics {PLAYER_STATS}
)"""
TEAM = f"STRUCT(teamId BIGINT, teamCity VARCHAR, teamName VARCHAR, teamTricode VARCHAR, score DOUBLE, statistics {TEAM_STATS}, players {PLAYER}[])"
BOX_SCORE = f"""STRUCT(
    gameId VARCHAR, gameTimeUTC VARCHAR, gameEt VARCHAR, gameStatusText VARCHAR, period DOUBLE, attendance DOUBLE,
    arena STRUCT(arenaName VARCHAR, arenaCity VARCHAR, arenaState VARCHAR), homeTeam {TEAM}, awayTeam {TEAM}
)"""

MANIFEST = "{'game_id': 'VARCHAR', 'feed': 'VARCHAR', 'season': 'VARCHAR', 'fetched_at': 'VARCHAR', 'bytes': 'BIGINT', 'sha256': 'VARCHAR', 'path': 'VARCHAR'}"

SEASON_FROM_PATH = r"regexp_extract(filename, '[\\/]([0-9]{4}-[0-9]{2})[\\/]', 1)"


def clock_seconds(expression: str) -> str:
    """SQL that turns a feed duration such as PT11M33.00S into seconds."""
    return (
        f"(CASE WHEN {expression} LIKE 'PT%' THEN "
        f"coalesce(TRY_CAST(nullif(regexp_extract({expression}, '([0-9]+)M', 1), '') AS DOUBLE), 0) * 60 + "
        f"coalesce(TRY_CAST(nullif(regexp_extract({expression}, '([0-9.]+)S', 1), '') AS DOUBLE), 0) END)"
    )


def has(qualifier: str) -> str:
    return f"coalesce(list_contains(a.qualifiers, '{qualifier}'), false)"


def raw_source(folder: Path, shape: str) -> str:
    """SQL that reads one feed's files, or an empty relation of the same shape if there are none."""
    if not any(folder.glob("*/*.json")):
        return f"(SELECT NULL::{shape} AS game, NULL::VARCHAR AS filename WHERE false)"
    pattern = (folder / "*" / "*.json").as_posix().replace("'", "''")
    return f"read_json('{pattern}', columns={{'game': '{shape}'}}, filename=true)"


def team_columns(side: str, other: str) -> str:
    stats = f"game.{side}.statistics"
    return f"""
        game.gameId AS game_id,
        game.{side}.teamTricode AS team,
        game.{other}.teamTricode AS opponent,
        {'true' if side == 'homeTeam' else 'false'} AS is_home,
        CAST(game.{side}.score AS INTEGER) AS points,
        CAST(game.{other}.score AS INTEGER) AS opponent_points,
        game.{side}.score > game.{other}.score AS won,
        CAST({stats}.fieldGoalsMade AS INTEGER) AS field_goals_made,
        CAST({stats}.fieldGoalsAttempted AS INTEGER) AS field_goal_attempts,
        CAST({stats}.threePointersMade AS INTEGER) AS threes_made,
        CAST({stats}.threePointersAttempted AS INTEGER) AS three_attempts,
        CAST({stats}.freeThrowsMade AS INTEGER) AS free_throws_made,
        CAST({stats}.freeThrowsAttempted AS INTEGER) AS free_throw_attempts,
        CAST({stats}.reboundsOffensive AS INTEGER) AS offensive_rebounds,
        CAST({stats}.reboundsDefensive AS INTEGER) AS defensive_rebounds,
        CAST({stats}.reboundsTotal AS INTEGER) AS rebounds,
        CAST({stats}.assists AS INTEGER) AS assists,
        CAST({stats}.steals AS INTEGER) AS steals,
        CAST({stats}.blocks AS INTEGER) AS blocks,
        CAST({stats}.turnoversTotal AS INTEGER) AS turnovers,
        CAST({stats}.foulsPersonal AS INTEGER) AS fouls,
        CAST({stats}.pointsInThePaint AS INTEGER) AS paint_points,
        CAST({stats}.pointsFastBreak AS INTEGER) AS fastbreak_points,
        CAST({stats}.pointsSecondChance AS INTEGER) AS second_chance_points,
        CAST({stats}.pointsFromTurnovers AS INTEGER) AS points_off_turnovers,
        CAST({stats}.benchPoints AS INTEGER) AS bench_points"""


def player_rows(side: str) -> str:
    return f"SELECT game.gameId AS game_id, game.{side}.teamTricode AS team, UNNEST(game.{side}.players) AS p FROM raw_box"


# (name in the checks table, expression over events, column in team_game)
CHECKS = [
    ("points", "SUM(points)", "points"),
    ("field-goal attempts", "COUNT(*) FILTER (WHERE is_field_goal)", "field_goal_attempts"),
    ("points in the paint", "SUM(points) FILTER (WHERE in_paint)", "paint_points"),
    ("fast-break points", "SUM(points) FILTER (WHERE fastbreak)", "fastbreak_points"),
    ("second-chance points", "SUM(points) FILTER (WHERE second_chance)", "second_chance_points"),
    ("points off turnovers", "SUM(points) FILTER (WHERE from_turnover)", "points_off_turnovers"),
]

COMMENTS = {
    "games": ("One row per game. From the NBA box score feed.", {
        "game_id": "The NBA's ten-digit game id. Regular-season ids start with 002.",
        "season": "Season the raw file was saved under, written like 2026-27.",
        "game_date": "Date of the game in U.S. Eastern time, the date the NBA lists it under.",
        "periods": "Periods played. 4 is regulation; each number above 4 is one overtime.",
    }),
    "team_game": ("One row per team per game: that team's box score line. Join a team's row to its opponent's row on game_id to see what the team allowed.", {
        "team": "Three-letter team code, for example GSW.",
        "opponent": "The other team in the game.",
        "paint_points": "Points this team scored in the paint.",
        "fastbreak_points": "Points this team scored on fast breaks.",
        "turnovers": "Player turnovers plus team turnovers.",
    }),
    "player_game": ("One row per player per game, including players who did not play. From the NBA box score feed.", {
        "person_id": "The NBA's id for the player. Use it to match players across games; names can repeat.",
        "played": "True if the player entered the game.",
        "not_playing_reason": "Why a player who did not play was out, as the feed codes it. Empty for players who played.",
        "minutes": "Minutes played, as a decimal: 34.5 is 34 minutes 30 seconds.",
        "seconds_played": "Time played in seconds, from the box score.",
        "plus_minus": "Team point margin while the player was on the floor.",
    }),
    "events": ("One row per play-by-play event. From the NBA live play-by-play feed.", {
        "action_number": "The feed's id for the event within its game. With game_id it identifies one event.",
        "order_number": "Sort by this for the order events happened in.",
        "lineup_order_number": "Use this, not order_number, to decide who was on the floor. It differs only for free throws, which count for the players on the floor at the foul that led to them.",
        "seconds_left_in_period": "Game clock at the event, in seconds remaining in the period.",
        "team": "Team the event is credited to. Empty for events such as the start of a period.",
        "defending_team": "The other team in the game: the defense, when the event is a shot.",
        "action_type": "What happened: 2pt, 3pt, freethrow, rebound, turnover, foul, substitution, heave and others.",
        "is_field_goal": "True for a field-goal attempt as the box score counts them. End-of-period heaves are not counted.",
        "made": "True for a made shot or free throw, false for a miss, empty for anything else.",
        "points": "Points scored on this event: 0, 1, 2 or 3.",
        "shot_distance": "Distance of the shot from the basket, in feet.",
        "x": "Court position along the length of the floor, 0 to 100.",
        "y": "Court position across the width of the floor, 0 to 100.",
        "in_paint": "True if the feed tags the event as points in the paint.",
        "fastbreak": "True if the feed tags the event as a fast break.",
        "second_chance": "True if the feed tags the event as a second-chance opportunity.",
        "from_turnover": "True if the feed tags the event as coming off a turnover.",
    }),
    "stints": ("One row per stretch a player spent on the floor without leaving, rebuilt from the substitution events. An event happened with a player on the floor when it shares the stint's game_id and period and its lineup_order_number is between from_order and to_order.", {
        "from_order": "order_number of the event that starts the stint: the substitution in, or the first event of the period.",
        "to_order": "order_number of the event that ends the stint: the substitution out, or the last event of the period.",
        "seconds": "Length of the stint in game-clock seconds.",
        "started_period": "True if the player was on the floor when the period began. The feed does not say who starts a period, so this is worked out from what the player did before any substitution.",
        "inferred": "True if the whole-period stint was added because the player logged no event in the period and the box score minutes require it.",
    }),
    "player_checks": ("Each player's floor time and plus-minus rebuilt from stints, compared with the box score. Use a player's on-court and off-court numbers only from games where time_ok is true.", {
        "time_ok": "True if the rebuilt floor time is within 2 seconds of the box score.",
        "plus_minus_ok": "True if the rebuilt plus-minus equals the box score.",
    }),
    "pulls": ("One row per raw file saved by pull_games.py, from its manifest. A game pulled twice has two rows per feed.", {}),
    "checks": ("Totals rebuilt from events, compared with the box score, per team per game. A row with ok = false needs a look before its game is used.", {}),
    "load_info": ("One row describing the build of this file.", {}),
}


NOT_ON_FLOOR = {"substitution", "timeout", "period", "game", "instantreplay", "stoppage", "ejection", "memo"}
STINT_COLUMNS = (
    "{'game_id': 'VARCHAR', 'team': 'VARCHAR', 'person_id': 'BIGINT', 'period': 'INTEGER', 'from_order': 'BIGINT', 'to_order': 'BIGINT', "
    "'from_seconds_left': 'DOUBLE', 'to_seconds_left': 'DOUBLE', 'seconds': 'DOUBLE', 'started_period': 'BOOLEAN', 'inferred': 'BOOLEAN'}"
)


def period_seconds(period: int) -> float:
    return 720.0 if period <= 4 else 300.0


def stints_for_game(game_id: str, events: list[tuple], played: dict[int, tuple[str, int]]) -> list[dict]:
    """Stretches each player spent on the floor in one game.

    events: (order_number, period, seconds_left, action_type, sub_type, person_id, assist, block, steal, foul_drawn), in order.
    played: person_id -> (team, seconds in the box score), for players who entered the game.

    The feed records substitutions during a period but not who starts one. A player
    started the period if, before any substitution of his own, he is subbed out or
    takes part in a play. A player who logs nothing all period is added afterwards
    when his team is short of five and the box score minutes call for it.

    Free throws are handled in the events table: lineup_order_number places each one
    at the foul that led to it, which is how the box score assigns plus-minus: a
    technical free throw at the technical foul, any other at the personal foul.
    """
    stints: list[dict] = []
    periods: dict[int, list[tuple]] = {}
    for row in events:
        periods.setdefault(row[1], []).append(row)

    def add(person, period, start, to_order, to_clock, inferred=False):
        from_order, from_clock, started = start
        stints.append({
            "game_id": game_id, "team": played[person][0], "person_id": person, "period": period,
            "from_order": from_order, "to_order": to_order, "from_seconds_left": from_clock, "to_seconds_left": to_clock,
            "seconds": max(from_clock - to_clock, 0.0), "started_period": started, "inferred": inferred,
        })

    bounds = {}
    for period, rows in periods.items():
        first_order, last_order, length = rows[0][0], rows[-1][0], period_seconds(period)
        bounds[period] = (first_order, last_order, length)
        on: dict[int, tuple] = {}
        left: set[int] = set()
        clock = length
        for order, _, seconds_left, action, sub_type, person, assist, block, steal, foul_drawn in rows:
            if seconds_left is not None:
                clock = seconds_left
            if action == "substitution":
                if person not in played:
                    continue
                if sub_type == "out":
                    if person in on:
                        add(person, period, on.pop(person), order, clock)
                    elif person not in left:
                        add(person, period, (first_order, length, True), order, clock)
                    left.add(person)
                elif sub_type == "in":
                    # The feed sometimes logs a play by the incoming player just before his
                    # substitution, at the same moment. He did not start the period.
                    if person not in on or on[person][2]:
                        on[person] = (order, clock, False)
            elif action not in NOT_ON_FLOOR and not (action == "foul" and "technical" in (sub_type or "").lower()):
                for involved in (person, assist, block, steal, foul_drawn):
                    if involved in played and involved not in on and involved not in left:
                        on[involved] = (first_order, length, True)
        for person, start in on.items():
            add(person, period, start, last_order, 0.0)

    rebuilt: dict[int, float] = {}
    for stint in stints:
        rebuilt[stint["person_id"]] = rebuilt.get(stint["person_id"], 0.0) + stint["seconds"]
    for period, (first_order, last_order, length) in sorted(bounds.items()):
        for team in sorted({team for team, _ in played.values()}):
            starters = sum(1 for s in stints if s["period"] == period and s["team"] == team and s["started_period"])
            in_period = {s["person_id"] for s in stints if s["period"] == period}
            short = sorted(
                ((box - rebuilt.get(person, 0.0), person) for person, (side, box) in played.items() if side == team and person not in in_period),
                reverse=True,
            )
            for missing, person in short:
                if starters >= 5 or missing < length - 2:
                    break
                add(person, period, (first_order, length, True), last_order, 0.0, inferred=True)
                rebuilt[person] = rebuilt.get(person, 0.0) + length
                starters += 1
    return stints


def build_stints(con) -> None:
    """Create the stints table from the events and the box score minutes."""
    played: dict[str, dict[int, tuple[str, int]]] = {}
    for game_id, person, team, seconds in con.execute("SELECT game_id, person_id, team, seconds_played FROM player_game WHERE played AND person_id IS NOT NULL").fetchall():
        played.setdefault(game_id, {})[person] = (team, seconds or 0)
    by_game: dict[str, list[tuple]] = {}
    for row in con.execute("""
        SELECT game_id, order_number, period, seconds_left_in_period, action_type, sub_type, person_id,
               assist_person_id, block_person_id, steal_person_id, foul_drawn_person_id
        FROM events WHERE period IS NOT NULL ORDER BY game_id, order_number
    """).fetchall():
        by_game.setdefault(row[0], []).append(row[1:])

    rows = [stint for game_id, events in by_game.items() for stint in stints_for_game(game_id, events, played.get(game_id, {}))]
    if not rows:
        con.execute("CREATE TABLE stints (game_id VARCHAR, team VARCHAR, person_id BIGINT, period INTEGER, from_order BIGINT, to_order BIGINT, from_seconds_left DOUBLE, to_seconds_left DOUBLE, seconds DOUBLE, started_period BOOLEAN, inferred BOOLEAN)")
        return
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "stints.jsonl"
        with open(path, "w", encoding="utf-8") as out:
            for row in rows:
                out.write(json.dumps(row) + "\n")
        con.execute(f"CREATE TABLE stints AS SELECT * FROM read_json('{path.as_posix().replace(chr(39), chr(39) * 2)}', format='newline_delimited', columns={STINT_COLUMNS}) ORDER BY game_id, period, from_order, person_id")


def build(raw_dir: Path, db_path: Path) -> dict:
    """Rebuild the warehouse at db_path from the raw files. Returns counts for the summary."""
    raw_dir = Path(raw_dir)
    db_path = Path(db_path)
    plays_dir, box_dir = raw_dir / "playbyplay", raw_dir / "boxscore"
    if not any(plays_dir.glob("*/*.json")) and not any(box_dir.glob("*/*.json")):
        raise SystemExit(f"Nothing to load: no game files under {raw_dir}. Run pipeline/pull_games.py first.")

    db_path.parent.mkdir(parents=True, exist_ok=True)
    building = db_path.with_name(db_path.name + ".building")
    for leftover in (building, building.with_name(building.name + ".wal")):
        if leftover.exists():
            leftover.unlink()

    con = duckdb.connect(str(building))
    try:
        con.execute(f"CREATE TEMP TABLE raw_box AS SELECT game, filename FROM {raw_source(box_dir, BOX_SCORE)}")
        con.execute(f"CREATE TEMP TABLE raw_plays AS SELECT game, filename FROM {raw_source(plays_dir, PLAY_BY_PLAY)}")

        con.execute(f"""
            CREATE TABLE games AS
            SELECT game.gameId AS game_id,
                   {SEASON_FROM_PATH} AS season,
                   TRY_CAST(substr(coalesce(game.gameEt, game.gameTimeUTC), 1, 10) AS DATE) AS game_date,
                   game.homeTeam.teamTricode AS home_team,
                   game.awayTeam.teamTricode AS away_team,
                   CAST(game.homeTeam.score AS INTEGER) AS home_points,
                   CAST(game.awayTeam.score AS INTEGER) AS away_points,
                   game.gameStatusText AS status,
                   CAST(game.period AS INTEGER) AS periods,
                   game.arena.arenaName AS arena,
                   CAST(game.attendance AS INTEGER) AS attendance,
                   game.gameTimeUTC AS tipoff_utc
            FROM raw_box
            ORDER BY game_date, game_id
        """)

        con.execute(f"""
            CREATE TABLE team_game AS
            SELECT * FROM (
                SELECT {team_columns('homeTeam', 'awayTeam')} FROM raw_box
                UNION ALL
                SELECT {team_columns('awayTeam', 'homeTeam')} FROM raw_box
            )
            ORDER BY game_id, is_home
        """)

        con.execute(f"""
            CREATE TABLE player_game AS
            SELECT game_id, team,
                   p.personId AS person_id,
                   p.name AS player,
                   p.position AS position,
                   coalesce(p.starter = '1', false) AS starter,
                   coalesce(p.played = '1', false) AS played,
                   p.status AS status,
                   p.notPlayingReason AS not_playing_reason,
                   p.notPlayingDescription AS not_playing_description,
                   round({clock_seconds('p.statistics.minutes')} / 60, 2) AS minutes,
                   CAST(round({clock_seconds('p.statistics.minutes')}) AS INTEGER) AS seconds_played,
                   CAST(p.statistics.points AS INTEGER) AS points,
                   CAST(p.statistics.reboundsTotal AS INTEGER) AS rebounds,
                   CAST(p.statistics.reboundsOffensive AS INTEGER) AS offensive_rebounds,
                   CAST(p.statistics.reboundsDefensive AS INTEGER) AS defensive_rebounds,
                   CAST(p.statistics.assists AS INTEGER) AS assists,
                   CAST(p.statistics.steals AS INTEGER) AS steals,
                   CAST(p.statistics.blocks AS INTEGER) AS blocks,
                   CAST(p.statistics.turnovers AS INTEGER) AS turnovers,
                   CAST(p.statistics.foulsPersonal AS INTEGER) AS fouls,
                   CAST(p.statistics.fieldGoalsMade AS INTEGER) AS field_goals_made,
                   CAST(p.statistics.fieldGoalsAttempted AS INTEGER) AS field_goal_attempts,
                   CAST(p.statistics.threePointersMade AS INTEGER) AS threes_made,
                   CAST(p.statistics.threePointersAttempted AS INTEGER) AS three_attempts,
                   CAST(p.statistics.freeThrowsMade AS INTEGER) AS free_throws_made,
                   CAST(p.statistics.freeThrowsAttempted AS INTEGER) AS free_throw_attempts,
                   CAST(p.statistics.plusMinusPoints AS INTEGER) AS plus_minus,
                   CAST(p.statistics.pointsInThePaint AS INTEGER) AS paint_points,
                   CAST(p.statistics.pointsFastBreak AS INTEGER) AS fastbreak_points
            FROM ({player_rows('homeTeam')} UNION ALL {player_rows('awayTeam')})
            ORDER BY game_id, team, starter DESC, minutes DESC
        """)

        con.execute(f"""
            CREATE TABLE events AS
            WITH unpacked AS (
                SELECT game.gameId AS game_id, UNNEST(game.actions) AS a FROM raw_plays
            )
            SELECT u.game_id,
                   CAST(a.actionNumber AS INTEGER) AS action_number,
                   a.orderNumber AS order_number,
                   CASE WHEN a.actionType = 'freethrow' AND coalesce(a.descriptor, '') = 'technical' THEN coalesce(
                            max(CASE WHEN a.actionType = 'foul' AND coalesce(a.subType, '') = 'technical' THEN a.orderNumber END)
                                OVER (PARTITION BY u.game_id, a.period ORDER BY a.orderNumber),
                            a.orderNumber)
                        WHEN a.actionType = 'freethrow' THEN coalesce(
                            max(CASE WHEN a.actionType = 'foul' AND coalesce(a.subType, '') <> 'technical' THEN a.orderNumber END)
                                OVER (PARTITION BY u.game_id, a.period ORDER BY a.orderNumber),
                            a.orderNumber)
                        ELSE a.orderNumber END AS lineup_order_number,
                   CAST(a.period AS INTEGER) AS period,
                   a.periodType AS period_type,
                   a.clock AS clock,
                   {clock_seconds('a.clock')} AS seconds_left_in_period,
                   a.teamTricode AS team,
                   CASE WHEN a.teamTricode = g.home_team THEN g.away_team
                        WHEN a.teamTricode = g.away_team THEN g.home_team END AS defending_team,
                   a.actionType AS action_type,
                   a.subType AS sub_type,
                   a.descriptor AS descriptor,
                   nullif(a.personId, 0) AS person_id,
                   a.playerNameI AS player,
                   a.description AS description,
                   coalesce(a.isFieldGoal = 1, false) AS is_field_goal,
                   CASE a.shotResult WHEN 'Made' THEN true WHEN 'Missed' THEN false END AS made,
                   CASE WHEN a.shotResult = 'Made' THEN
                       CASE a.actionType WHEN '2pt' THEN 2 WHEN '3pt' THEN 3 WHEN 'heave' THEN 3 WHEN 'freethrow' THEN 1 ELSE 0 END
                   ELSE 0 END AS points,
                   a.shotDistance AS shot_distance,
                   a.x AS x,
                   a.y AS y,
                   {has('pointsinthepaint')} AS in_paint,
                   {has('fastbreak')} AS fastbreak,
                   {has('2ndchance')} AS second_chance,
                   {has('fromturnover')} AS from_turnover,
                   a.qualifiers AS qualifiers,
                   TRY_CAST(a.scoreHome AS INTEGER) AS score_home,
                   TRY_CAST(a.scoreAway AS INTEGER) AS score_away,
                   a.assistPersonId AS assist_person_id,
                   a.blockPersonId AS block_person_id,
                   a.stealPersonId AS steal_person_id,
                   a.foulDrawnPersonId AS foul_drawn_person_id
            FROM unpacked u
            LEFT JOIN games g ON g.game_id = u.game_id
            ORDER BY u.game_id, a.orderNumber
        """)

        con.execute("""
            CREATE VIEW shots AS
            SELECT game_id, action_number, period, seconds_left_in_period, team, defending_team, person_id, player,
                   action_type AS shot_type, sub_type, made, points, shot_distance, x, y,
                   in_paint, fastbreak, second_chance, from_turnover, assist_person_id, block_person_id
            FROM events
            WHERE is_field_goal
        """)

        manifest = raw_dir / "manifest.jsonl"
        if manifest.exists() and manifest.stat().st_size:
            path = manifest.as_posix().replace("'", "''")
            con.execute(f"CREATE TABLE pulls AS SELECT * FROM read_json('{path}', format='newline_delimited', columns={MANIFEST})")
        else:
            con.execute("CREATE TABLE pulls (game_id VARCHAR, feed VARCHAR, season VARCHAR, fetched_at VARCHAR, bytes BIGINT, sha256 VARCHAR, path VARCHAR)")

        measures = ", ".join(f"coalesce({expression}, 0) AS m{number}" for number, (_, expression, _) in enumerate(CHECKS))
        pieces = " UNION ALL ".join(
            f"SELECT t.game_id, t.team, '{name}' AS measure, CAST(e.m{number} AS BIGINT) AS from_events, CAST(t.{column} AS BIGINT) AS box_score "
            f"FROM team_game t JOIN totals e ON e.game_id = t.game_id AND e.team = t.team"
            for number, (name, _, column) in enumerate(CHECKS)
        )
        con.execute(f"""
            CREATE TABLE checks AS
            WITH totals AS (SELECT game_id, team, {measures} FROM events WHERE team IS NOT NULL GROUP BY game_id, team)
            SELECT *, from_events = box_score AS ok FROM ({pieces}) ORDER BY game_id, team, measure
        """)

        build_stints(con)
        con.execute("""
            CREATE TABLE player_checks AS
            WITH floor_time AS (
                SELECT game_id, person_id, sum(seconds) AS seconds, bool_or(inferred) AS inferred FROM stints GROUP BY game_id, person_id
            ), scoring AS (
                SELECT s.game_id, s.person_id, sum(CASE WHEN e.team = s.team THEN e.points ELSE -e.points END) AS plus_minus
                FROM stints s
                JOIN events e ON e.game_id = s.game_id AND e.period = s.period
                             AND e.lineup_order_number BETWEEN s.from_order AND s.to_order AND e.points > 0
                GROUP BY s.game_id, s.person_id
            )
            SELECT p.game_id, p.team, p.person_id, p.player,
                   p.seconds_played AS box_seconds,
                   CAST(round(coalesce(t.seconds, 0)) AS INTEGER) AS stint_seconds,
                   p.plus_minus AS box_plus_minus,
                   CAST(coalesce(sc.plus_minus, 0) AS INTEGER) AS stint_plus_minus,
                   coalesce(t.inferred, false) AS inferred,
                   abs(p.seconds_played - coalesce(t.seconds, 0)) <= 2 AS time_ok,
                   p.plus_minus = coalesce(sc.plus_minus, 0) AS plus_minus_ok
            FROM player_game p
            LEFT JOIN floor_time t ON t.game_id = p.game_id AND t.person_id = p.person_id
            LEFT JOIN scoring sc ON sc.game_id = p.game_id AND sc.person_id = p.person_id
            WHERE p.played AND p.game_id IN (SELECT DISTINCT game_id FROM events)
            ORDER BY p.game_id, p.team, p.person_id
        """)

        duplicates = {
            "games": con.execute("SELECT count(*) - count(DISTINCT game_id) FROM games").fetchone()[0],
            "team_game": con.execute("SELECT count(*) - count(DISTINCT (game_id, team)) FROM team_game").fetchone()[0],
            "player_game": con.execute("SELECT count(*) - count(DISTINCT (game_id, person_id)) FROM player_game").fetchone()[0],
            "events": con.execute("SELECT count(*) - count(DISTINCT (game_id, action_number)) FROM events").fetchone()[0],
        }

        counts = {table: con.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in ("games", "team_game", "player_game", "events", "shots", "stints", "pulls", "checks", "player_checks")}
        counts["time_ok"], counts["plus_minus_ok"], counts["both_ok"] = con.execute(
            "SELECT count(*) FILTER (WHERE time_ok), count(*) FILTER (WHERE plus_minus_ok), count(*) FILTER (WHERE time_ok AND plus_minus_ok) FROM player_checks"
        ).fetchone()
        counts["checks_ok"] = con.execute("SELECT count(*) FROM checks WHERE ok").fetchone()[0]
        counts["games_with_events"] = con.execute("SELECT count(DISTINCT game_id) FROM events").fetchone()[0]
        counts["duplicates"] = {table: number for table, number in duplicates.items() if number}
        counts["mismatches"] = con.execute("SELECT game_id, team, measure, from_events, box_score FROM checks WHERE NOT ok ORDER BY ALL LIMIT 20").fetchall()
        dates = con.execute("SELECT min(game_date), max(game_date) FROM games").fetchone()
        counts["first_date"], counts["last_date"] = (str(d) if d is not None else None for d in dates)

        con.execute(
            "CREATE TABLE load_info AS SELECT ?::VARCHAR AS loaded_at_utc, ?::VARCHAR AS duckdb_version, ?::BIGINT AS games, ?::BIGINT AS events, ?::BIGINT AS checks, ?::BIGINT AS checks_ok",
            [dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), duckdb.__version__, counts["games"], counts["events"], counts["checks"], counts["checks_ok"]],
        )

        for table, (about, columns) in COMMENTS.items():
            con.execute(f"COMMENT ON TABLE {table} IS '{about.replace(chr(39), chr(39) * 2)}'")
            for column, text in columns.items():
                con.execute(f"COMMENT ON COLUMN {table}.{column} IS '{text.replace(chr(39), chr(39) * 2)}'")
        con.execute("COMMENT ON VIEW shots IS 'The field-goal attempts in events, one row per shot. defending_team is the team that allowed the shot.'")
        con.execute("CHECKPOINT")
    finally:
        con.close()

    try:
        building.replace(db_path)
    except PermissionError:
        raise SystemExit(f"Could not replace {db_path}: another program has it open. Close it and run this again. The new build is at {building}.")
    return counts


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rebuild data/warehouse.duckdb from the raw game files.")
    parser.add_argument("--raw", default=str(ROOT / "data" / "raw"), help="folder of raw files (default data/raw)")
    parser.add_argument("--db", default=str(ROOT / "data" / "warehouse.duckdb"), help="database file to build (default data/warehouse.duckdb)")
    args = parser.parse_args(argv)

    counts = build(Path(args.raw), Path(args.db))
    span = f", {counts['first_date']} to {counts['last_date']}" if counts["first_date"] else ""
    print(f"Loaded {counts['games']} games{span} into {args.db}")
    print(f"  team_game {counts['team_game']}, player_game {counts['player_game']}, events {counts['events']}, shots {counts['shots']}, stints {counts['stints']}")
    if counts["games_with_events"] != counts["games"]:
        print(f"  {counts['games_with_events']} games have play-by-play and {counts['games']} have a box score. Run the pull again to fill the gap.")
    print(f"  Checks: {counts['checks_ok']} of {counts['checks']} event totals match the box scores.")
    for game_id, team, measure, ours, theirs in counts["mismatches"]:
        print(f"    differs: {game_id} {team} {measure}: {ours} from events, {theirs} in the box score")
    if counts["player_checks"]:
        print(f"  Floor time rebuilt from substitutions matches the box score for {counts['time_ok']} of {counts['player_checks']} player-games; plus-minus matches for {counts['plus_minus_ok']}.")
    for table, number in counts["duplicates"].items():
        print(f"  WARNING: {table} has {number} duplicate rows. Do not use it until that is explained.")
    print("Next: python pipeline/ask.py --tables")
    return 0


if __name__ == "__main__":
    sys.exit(main())
