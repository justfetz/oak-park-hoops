"""Each team's weakest number out of ten team stats, from the local warehouse.

These are the numbers behind the page "30 teams, 30 resolutions".

    python pipeline/resolutions.py
    python pipeline/resolutions.py --json
    python pipeline/resolutions.py --check pipeline/snapshots/resolutions_2026-12-29.json

For each stat, a team's gap is how far it sits from the average of all the
teams, in standard deviations, counted on the side that hurts. The stat with
the biggest gap is the team's resolution. Rank 1 is the best team in that stat
and the highest rank is the worst.

Percentages are totals over the window (makes divided by attempts). The other
stats are averages per game, not per possession. At the rim means a shot from
under --rim-feet feet (default 4).

--check computes the same window as a saved result and says whether the two
agree. The site check compares the page with the saved result.

Requires Python 3.10+ and duckdb. Build the warehouse first with load_games.py.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# key, a higher number is worse, the resolution, how the number reads on a card, the stat in full.
# The order matters only when two gaps are exactly equal: the earlier stat wins.
STATS = [
    ("opp_rim_pct", True, "Protect the rim", "{v}% allowed at the rim", "Opponent shooting within four feet"),
    ("opp_fastbreak", True, "Get back on defense", "{v} fast-break points allowed", "Opponent fast-break points a game"),
    ("opp_second", True, "Box out", "{v} second-chance points allowed", "Opponent second-chance points a game"),
    ("opp_fta", True, "Stop fouling", "{v} opponent free throws a game", "Opponent free-throw attempts a game"),
    ("turnovers", True, "Take care of the ball", "{v} turnovers a game", "Turnovers a game"),
    ("ft_pct", False, "Make the free throws", "{v}% at the line", "Free-throw percentage"),
    ("three_pct", False, "Make more threes", "{v}% from three", "Three-point percentage"),
    ("fastbreak", False, "Run more", "{v} fast-break points a game", "Fast-break points a game"),
    ("paint", False, "Get to the paint", "{v} paint points a game", "Points in the paint a game"),
    ("assisted_pct", False, "Share the ball", "{v}% of baskets assisted", "Made baskets that were assisted"),
]
RESOLUTION = {key: title for key, _, title, _, _ in STATS}
CARD_LINE = {key: line for key, _, _, line, _ in STATS}


def ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def team_stats(con, first: str, last: str, rim_feet: float) -> list[dict]:
    """One row per team: its ten stats over the games in the window."""
    rows = con.execute(
        f"""WITH span AS (
                SELECT game_id FROM games WHERE game_date BETWEEN CAST($first AS DATE) AND CAST($last AS DATE)),
            rim AS (
                SELECT defending_team AS team, 100.0 * count(*) FILTER (WHERE made) / count(*) AS opp_rim_pct
                FROM shots WHERE shot_distance < {float(rim_feet)} AND game_id IN (SELECT game_id FROM span)
                GROUP BY defending_team)
            SELECT a.team, count(*) AS games,
                   100.0 * sum(a.threes_made) / nullif(sum(a.three_attempts), 0) AS three_pct,
                   100.0 * sum(a.free_throws_made) / nullif(sum(a.free_throw_attempts), 0) AS ft_pct,
                   avg(a.turnovers) AS turnovers,
                   avg(a.fastbreak_points) AS fastbreak,
                   avg(a.paint_points) AS paint,
                   100.0 * sum(a.assists) / nullif(sum(a.field_goals_made), 0) AS assisted_pct,
                   avg(o.fastbreak_points) AS opp_fastbreak,
                   avg(o.second_chance_points) AS opp_second,
                   avg(o.free_throw_attempts) AS opp_fta,
                   any_value(r.opp_rim_pct) AS opp_rim_pct
            FROM team_game a
            JOIN team_game o ON o.game_id = a.game_id AND o.team = a.opponent
            LEFT JOIN rim r ON r.team = a.team
            WHERE a.game_id IN (SELECT game_id FROM span)
            GROUP BY a.team ORDER BY a.team""",
        {"first": first, "last": last},
    ).fetchall()
    columns = [d[0] for d in con.description]
    return [dict(zip(columns, row)) for row in rows]


def pick(teams: list[dict], names: dict[str, str]) -> tuple[list[dict], list[str]]:
    """Each team's biggest gap, and the stats that could not be compared."""
    scale, skipped = {}, []
    for key, _, _, _, _ in STATS:
        values = [t[key] for t in teams]
        if any(v is None or not math.isfinite(v) for v in values) or len(values) < 2 or statistics.pstdev(values) == 0:
            skipped.append(key)  # a team has no number for it, or every team has the same one
        else:
            scale[key] = (statistics.mean(values), statistics.pstdev(values), values)

    picked = []
    for t in teams:
        best = None
        for key, higher_is_worse, _, _, _ in STATS:
            if key not in scale:
                continue
            mean, spread, values = scale[key]
            gap = (t[key] - mean) / spread * (1 if higher_is_worse else -1)
            if best is None or gap > best[0]:
                better = sum(1 for v in values if (v < t[key] if higher_is_worse else v > t[key]))
                best = (gap, key, better + 1, mean)
        if best is not None:
            gap, key, rank, mean = best
            picked.append({
                "team": t["team"], "name": names.get(t["team"], t["team"]), "games": t["games"], "metric": key,
                "value": round(t[key], 1), "rank": rank, "league": round(mean, 1), "z": round(gap, 2),
            })
    picked.sort(key=lambda row: (-row["z"], row["team"]))  # biggest gap first; equal gaps by team code
    return picked, skipped


def compute(db: Path, first: str | None = None, last: str | None = None, rim_feet: float = 4.0) -> dict:
    import duckdb

    from on_off import TEAM_NAMES

    con = duckdb.connect(str(db), read_only=True)
    try:
        low, high = con.execute("SELECT CAST(min(game_date) AS VARCHAR), CAST(max(game_date) AS VARCHAR) FROM games").fetchone()
        first, last = first or low, last or high
        games = con.execute(
            "SELECT count(*) FROM games WHERE game_date BETWEEN CAST(? AS DATE) AND CAST(? AS DATE)", [first, last]
        ).fetchone()[0]
        teams, skipped = pick(team_stats(con, first, last, rim_feet), TEAM_NAMES)
    finally:
        con.close()
    result = {"from": first, "through": last, "games": games, "rim_feet": rim_feet, "teams": teams}
    if skipped:
        result["skipped"] = skipped
    return result


def differences(saved: dict, fresh: dict) -> list[str]:
    """What a fresh run says differently from a saved result. Empty when they agree."""
    found = [f"{key}: saved {saved.get(key)!r}, now {fresh.get(key)!r}" for key in ("from", "through", "games", "rim_feet", "skipped") if saved.get(key) != fresh.get(key)]
    before, after = ({row["team"]: row for row in result["teams"]} for result in (saved, fresh))
    for team in sorted(set(before) | set(after)):
        if before.get(team) != after.get(team):
            found.append(f"{team}: saved {before.get(team)}, now {after.get(team)}")
    if not found and [row["team"] for row in saved["teams"]] != [row["team"] for row in fresh["teams"]]:
        found.append("the teams are in a different order")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Each team's weakest number out of ten team stats.")
    parser.add_argument("--from", dest="first", help="first game date to include, for example 2026-11-14 (default: the earliest in the warehouse)")
    parser.add_argument("--through", dest="last", help="last game date to include (default: the latest in the warehouse)")
    parser.add_argument("--rim-feet", type=float, default=4.0, help="a shot from under this many feet counts as at the rim (default 4)")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    parser.add_argument("--check", metavar="FILE", help="compute the same window as this saved result and report any difference")
    parser.add_argument("--db", default=str(ROOT / "data" / "warehouse.duckdb"), help="database file (default data/warehouse.duckdb)")
    args = parser.parse_args(argv)

    db = Path(args.db)
    if not db.exists():
        print(f"No warehouse at {db}. Build it with: python pipeline/load_games.py")
        return 1

    if args.check:
        saved = json.loads(Path(args.check).read_text(encoding="utf-8"))
        fresh = compute(db, saved["from"], saved["through"], saved.get("rim_feet", 4.0))
        found = differences(saved, fresh)
        for line in found:
            print("differs", line)
        print(f"{args.check}: {'matches the warehouse' if not found else str(len(found)) + ' difference(s)'} ({fresh['games']} games, {fresh['from']} to {fresh['through']}).")
        return 1 if found else 0

    result = compute(db, args.first, args.last, args.rim_feet)
    if args.json:
        print(json.dumps(result, indent=1))
        return 0
    if not result["games"]:
        print(f"No games in the warehouse between {result['from']} and {result['through']}.")
        return 1
    print(f"Games of {result['from']} to {result['through']}: {result['games']} in all. The biggest gaps come first.")
    for row in result["teams"]:
        number = CARD_LINE[row["metric"]].format(v=f"{row['value']:.1f}")
        print(f"  {row['name']:<14} {RESOLUTION[row['metric']]:<22} {number:<36} {ordinal(row['rank'])} of {len(result['teams'])}, average team {row['league']:.1f}")
    if result.get("skipped"):
        print("Not compared, because a team has no number for it or every team has the same one:", ", ".join(result["skipped"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
