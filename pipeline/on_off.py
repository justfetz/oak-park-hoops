"""A team's numbers with one player on the floor and off it, from the local warehouse.

    python pipeline/on_off.py 203076:WAS 203110:GSW --from 2026-11-14 --through 2026-12-29 --games 20
    python pipeline/on_off.py 203076:WAS --json

Each argument is a player's NBA person id and his team code. --games N keeps the
team's N most recent games inside the date window. Off the floor covers every
team minute without the player, including games he missed.

At the rim means a shot from under --rim-feet feet (default 4).

Requires Python 3.10+ and duckdb. Build the warehouse first with load_games.py.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent

TEAM_NAMES = {
    "ATL": "Atlanta", "BKN": "Brooklyn", "BOS": "Boston", "CHA": "Charlotte", "CHI": "Chicago", "CLE": "Cleveland",
    "DAL": "Dallas", "DEN": "Denver", "DET": "Detroit", "GSW": "Golden State", "HOU": "Houston", "IND": "Indiana",
    "LAC": "L.A. Clippers", "LAL": "L.A. Lakers", "MEM": "Memphis", "MIA": "Miami", "MIL": "Milwaukee", "MIN": "Minnesota",
    "NOP": "New Orleans", "NYK": "New York", "OKC": "Oklahoma City", "ORL": "Orlando", "PHI": "Philadelphia", "PHX": "Phoenix",
    "POR": "Portland", "SAC": "Sacramento", "SAS": "San Antonio", "TOR": "Toronto", "UTA": "Utah", "WAS": "Washington",
}


def one_player(con, person: int, team: str, first: str, last: str, games: int | None, rim_feet: float) -> dict:
    """On-floor and off-floor numbers for one player with one team."""
    con.execute("DROP TABLE IF EXISTS team_games")
    con.execute(
        """CREATE TEMP TABLE team_games AS
           SELECT g.game_id, g.game_date, 4 * 720 + greatest(g.periods - 4, 0) * 300 AS game_seconds
           FROM games g JOIN team_game t USING (game_id)
           WHERE t.team = ? AND g.game_date BETWEEN CAST(? AS DATE) AND CAST(? AS DATE)
             AND g.game_id IN (SELECT DISTINCT game_id FROM events)
           ORDER BY g.game_date DESC, g.game_id DESC LIMIT ?""",
        [team, first, last, games if games is not None else 10_000],
    )
    con.execute("DROP TABLE IF EXISTS target")
    con.execute("CREATE TEMP TABLE target AS SELECT * FROM stints WHERE person_id = ? AND team = ? AND game_id IN (SELECT game_id FROM team_games)", [person, team])
    team_games, first_game, last_game, total = con.execute("SELECT count(*), min(game_date), max(game_date), coalesce(sum(game_seconds), 0) FROM team_games").fetchone()
    name = con.execute("SELECT any_value(player) FROM player_game WHERE person_id = ?", [person]).fetchone()[0]
    played, checked = con.execute(
        "SELECT count(*), count(*) FILTER (WHERE time_ok AND plus_minus_ok) FROM player_checks WHERE person_id = ? AND team = ? AND game_id IN (SELECT game_id FROM team_games)",
        [person, team],
    ).fetchone()
    on_seconds = con.execute("SELECT coalesce(sum(seconds), 0) FROM target").fetchone()[0]
    rows = con.execute(
        f"""WITH plays AS (
                SELECT e.team, e.defending_team, e.points, e.is_field_goal, e.made, e.in_paint, e.shot_distance,
                       EXISTS (SELECT 1 FROM target s WHERE s.game_id = e.game_id AND s.period = e.period
                               AND e.lineup_order_number BETWEEN s.from_order AND s.to_order) AS is_on
                FROM events e WHERE e.game_id IN (SELECT game_id FROM team_games))
            SELECT is_on,
                   count(*) FILTER (WHERE is_field_goal AND defending_team = $team AND shot_distance < {float(rim_feet)}) AS opp_rim_att,
                   count(*) FILTER (WHERE is_field_goal AND defending_team = $team AND shot_distance < {float(rim_feet)} AND made) AS opp_rim_made,
                   coalesce(sum(points) FILTER (WHERE team = $team AND in_paint), 0) AS team_paint_points,
                   coalesce(sum(points) FILTER (WHERE defending_team = $team AND in_paint), 0) AS opp_paint_points,
                   coalesce(sum(points) FILTER (WHERE team = $team), 0) AS team_points,
                   coalesce(sum(points) FILTER (WHERE defending_team = $team), 0) AS opp_points
            FROM plays GROUP BY is_on""",
        {"team": team},
    ).fetchall()
    by_state = {bool(r[0]): r[1:] for r in rows}

    def state(is_on: bool) -> dict:
        rim_att, rim_made, team_paint, opp_paint, team_points, opp_points = by_state.get(is_on, (0, 0, 0, 0, 0, 0))
        seconds = on_seconds if is_on else total - on_seconds
        per48 = lambda value: round(value * 2880 / seconds, 1) if seconds else None
        return {
            "team_paint_per48": per48(team_paint),
            "opp_paint_per48": per48(opp_paint),
            "team_points_per48": per48(team_points),
            "opp_points_per48": per48(opp_points),
            "opp_rim_made": rim_made,
            "opp_rim_att": rim_att,
            "opp_rim_pct": round(100 * rim_made / rim_att, 1) if rim_att else None,
        }

    return {
        "person_id": person, "player": name, "team": team, "team_name": TEAM_NAMES.get(team, team),
        "first_game": str(first_game), "last_game": str(last_game), "team_games": team_games,
        "played": played, "games_matching_box_score": checked,
        "minutes_on": round(on_seconds / 60), "minutes_off": round((total - on_seconds) / 60),
        "on": state(True), "off": state(False),
    }


def compute(db: Path, players: list[tuple[int, str]], first: str | None = None, last: str | None = None, games: int | None = None, rim_feet: float = 4.0) -> dict:
    con = duckdb.connect(str(db), read_only=True)
    try:
        low, high = con.execute("SELECT CAST(min(game_date) AS VARCHAR), CAST(max(game_date) AS VARCHAR) FROM games").fetchone()
        first, last = first or low, last or high
        league = con.execute(
            f"""SELECT count(DISTINCT s.game_id), count(*), count(*) FILTER (WHERE s.made)
                FROM shots s JOIN games g USING (game_id)
                WHERE s.shot_distance < {float(rim_feet)} AND g.game_date BETWEEN CAST(? AS DATE) AND CAST(? AS DATE)""",
            [first, last],
        ).fetchone()
        checks = con.execute("SELECT count(*), count(*) FILTER (WHERE time_ok AND plus_minus_ok) FROM player_checks").fetchone()
        return {
            "from": first, "through": last, "games_per_team": games, "rim_feet": rim_feet,
            "league": {"games": league[0], "rim_att": league[1], "rim_made": league[2], "rim_pct": round(100 * league[2] / league[1], 1) if league[1] else None},
            "player_games_checked": checks[0], "player_games_matching_box_score": checks[1],
            "players": [one_player(con, person, team, first, last, games, rim_feet) for person, team in players],
        }
    finally:
        con.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="A team's numbers with one player on the floor and off it.")
    parser.add_argument("players", nargs="+", metavar="ID:TEAM", help="NBA person id and team code, for example 203076:WAS")
    parser.add_argument("--from", dest="first", help="first game date to include, for example 2026-11-14 (default: the earliest in the warehouse)")
    parser.add_argument("--through", dest="last", help="last game date to include (default: the latest in the warehouse)")
    parser.add_argument("--games", type=int, help="keep only each team's most recent N games in the window")
    parser.add_argument("--rim-feet", type=float, default=4.0, help="a shot from under this many feet counts as at the rim (default 4)")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    parser.add_argument("--db", default=str(ROOT / "data" / "warehouse.duckdb"), help="database file (default data/warehouse.duckdb)")
    args = parser.parse_args(argv)

    db = Path(args.db)
    if not db.exists():
        print(f"No warehouse at {db}. Build it with: python pipeline/load_games.py")
        return 1
    players = [(int(item.split(":")[0]), item.split(":")[1].upper()) for item in args.players]
    result = compute(db, players, args.first, args.last, args.games, args.rim_feet)
    if args.json:
        print(json.dumps(result, indent=1))
        return 0
    league = result["league"]
    print(f"Games of {result['from']} to {result['through']}. League at the rim (under {result['rim_feet']:g} ft): {league['rim_made']}/{league['rim_att']} = {league['rim_pct']}% in {league['games']} games.")
    for p in result["players"]:
        print(f"\n{p['player']}, {p['team_name']}: {p['team_games']} team games, {p['first_game']} to {p['last_game']}. Played {p['played']}; {p['games_matching_box_score']} match the box score.")
        for label, key, minutes in (("on ", "on", p["minutes_on"]), ("off", "off", p["minutes_off"])):
            s = p[key]
            print(f"  {label} {minutes:>4} min | team paint points per 48: {s['team_paint_per48']} | opponents at the rim: {s['opp_rim_made']}/{s['opp_rim_att']} = {s['opp_rim_pct']}% | points per 48: {s['team_points_per48']} for, {s['opp_points_per48']} against")
    return 0


if __name__ == "__main__":
    sys.exit(main())
