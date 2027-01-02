"""Offensive rebounding: what a board is worth, what crashing costs, and whether it decides games.

These are the numbers behind finding No. 4.

    python pipeline/glass.py
    python pipeline/glass.py --json
    python pipeline/glass.py --check pipeline/snapshots/glass_2026-12-29.json
    python pipeline/glass.py --seasons --save data/derived/glass_seasons.json

--seasons reads the game logs saved by pull_seasons.py instead of the warehouse.
Those cover whole seasons but hold box scores only, so that mode answers who
wins and leaves out what a board is worth and what crashing costs.

How each number is made:

  Share of misses rebounded   offensive rebounds / (offensive rebounds + the opponent's defensive
                              rebounds), from the box scores. Rebounds credited to a player only.
  What a board is worth       Points a team scores after a player's offensive rebound and before the
                              ball changes hands, from the play-by-play.
  What crashing costs         After a player's defensive rebound, does the rebounding team's next shot
                              or trip to the line come on a fast break, as the NBA marks it?
  Who wins                    In each game, the team that was better at one thing (shooting, turnovers,
                              the glass, free throws): how often did it win?

Shooting is effective field-goal percentage, (FGM + 0.5 x 3PM) / FGA. Turnover rate is
TOV / (FGA + 0.44 x FTA + TOV). Free-throw rate is FTM / FGA. Possessions are estimated as
FGA - ORB + TOV + 0.44 x FTA.

--check computes the same window as a saved result and says whether the two agree.

Requires Python 3.10+ and duckdb. Build the warehouse first with load_games.py.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import defaultdict, namedtuple
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

Play = namedtuple("Play", "team kind sub made points fastbreak no_person")

# key, label, a higher number is better
FACTORS = [
    ("shooting", "Shooting (effective field-goal percentage)", True),
    ("free_throws", "Free-throw rate", True),
    ("turnovers", "Turnover rate", False),
    ("glass", "Share of own misses rebounded", True),
    ("extra", "Extra possessions (offensive rebounds + forced turnovers - own turnovers)", True),
    ("count", "Offensive rebounds, raw count", True),
]


def final_free_throw(sub: str | None) -> bool:
    """'2 of 2' and '1 of 1' are the last of a trip; '1 of 2' is not."""
    parts = (sub or "").split(" of ")
    return len(parts) == 2 and parts[0].strip() == parts[1].strip()


def second_chances(plays: list[Play]) -> tuple[int, int, int]:
    """Possessions kept alive by a player's offensive rebound, those rebounds, and the points that followed.

    The possession runs until the team scores, turns it over, loses the rebound, or the period ends.
    """
    possessions = rebounds = points = 0
    holder = None
    for i, p in enumerate(plays):
        following = plays[i + 1].kind if i + 1 < len(plays) else "period"
        if p.kind == "rebound" and p.sub == "offensive" and not p.no_person:
            if holder != p.team:
                possessions += 1
                holder = p.team
            rebounds += 1
        elif holder is not None:
            if p.kind in ("2pt", "3pt", "freethrow") and p.team == holder:
                points += p.points
                if p.kind == "freethrow":
                    if final_free_throw(p.sub) and p.made:
                        holder = None
                elif p.made and following != "freethrow":      # a basket ends it, unless a free throw follows
                    holder = None
            elif p.kind in ("turnover", "period") or (p.kind == "rebound" and p.sub == "defensive") or (p.kind in ("2pt", "3pt") and p.team != holder):
                holder = None
    return possessions, rebounds, points


def run_outs(plays: list[Play], other: dict[str, str]) -> dict[str, list[int]]:
    """For each team that lost the rebound: defensive rebounds conceded, fast-break chances that followed, and their points.

    A chance is the rebounding team's next shot or free-throw trip, when the NBA marks it as a fast break.
    A turnover, a timeout, a jump ball or another rebound before that shot ends the look.
    """
    found: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    run = None                                                   # [rebounding team, team that missed, took a chance]
    for i, p in enumerate(plays):
        following = plays[i + 1].kind if i + 1 < len(plays) else "period"
        if p.kind == "rebound" and p.sub == "defensive" and p.team in other:
            run = None if p.no_person else [p.team, other[p.team], False]
            if run:
                found[run[1]][0] += 1
        elif run is not None:
            if p.kind in ("2pt", "3pt", "freethrow") and p.team == run[0]:
                if not p.fastbreak:
                    run = None
                    continue
                if not run[2]:
                    run[2] = True
                    found[run[1]][1] += 1
                found[run[1]][2] += p.points
                if p.kind == "freethrow":
                    if final_free_throw(p.sub):
                        run = None
                elif not (p.made and following == "freethrow"):  # a miss ends it; so does a basket with no free throw after
                    run = None
            elif p.kind in ("turnover", "period", "timeout", "jumpball", "rebound") or (p.kind in ("2pt", "3pt") and p.team != run[0]):
                run = None
    return found


def measures(row: dict) -> dict:
    """The six things a team can win in one game. None when the box score lacks a number."""
    try:
        return {
            "shooting": (row["fgm"] + 0.5 * row["threes"]) / row["fga"],
            "free_throws": row["ftm"] / row["fga"],
            "turnovers": row["tov"] / (row["fga"] + 0.44 * row["fta"] + row["tov"]),
            "glass": row["orb"] / (row["orb"] + row["opp_drb"]),
            "extra": row["orb"] + row["opp_tov"] - row["tov"],
            "count": row["orb"],
        }
    except (TypeError, ZeroDivisionError):
        return {}


def who_won(games: dict[str, list[dict]]) -> list[dict]:
    """For each factor: games where one team was better at it, and how many of those that team won."""
    table = []
    for key, label, higher_is_better in FACTORS:
        won = of = 0
        for pair in games.values():
            if len(pair) != 2 or key not in pair[0]["m"] or key not in pair[1]["m"] or pair[0]["m"][key] == pair[1]["m"][key]:
                continue
            better = pair[0] if (pair[0]["m"][key] > pair[1]["m"][key]) == higher_is_better else pair[1]
            of += 1
            won += bool(better["won"])
        table.append({"key": key, "label": label, "won": won, "of": of, "pct": round(100 * won / of, 1) if of else None})
    return table


def solve(matrix: list[list[float]], right: list[float]) -> list[float]:
    """Gaussian elimination with pivoting, for the small system behind the weights."""
    n = len(right)
    rows = [matrix[i][:] + [right[i]] for i in range(n)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(rows[r][col]))
        rows[col], rows[pivot] = rows[pivot], rows[col]
        for r in range(col + 1, n):
            factor = rows[r][col] / rows[col][col]
            rows[r] = [a - factor * b for a, b in zip(rows[r], rows[col])]
    answer = [0.0] * n
    for r in range(n - 1, -1, -1):
        answer[r] = (rows[r][n] - sum(rows[r][c] * answer[c] for c in range(r + 1, n))) / rows[r][r]
    return answer


def weights(games: dict[str, list[dict]]) -> dict | None:
    """Points of margin that go with a one-standard-deviation edge in each of the four factors, fitted together."""
    keys = ["shooting", "turnovers", "glass", "free_throws"]
    margins, edges = [], []
    for pair in games.values():
        if len(pair) != 2 or any(k not in pair[0]["m"] or k not in pair[1]["m"] for k in keys):
            continue
        home, away = (pair[0], pair[1]) if pair[0]["is_home"] else (pair[1], pair[0])
        margins.append(home["margin"])
        edges.append([home["m"][k] - away["m"][k] for k in keys])
    if len(margins) < 30:
        return None
    columns = list(zip(*edges))
    means = [statistics.mean(c) for c in columns]
    spreads = [statistics.pstdev(c) for c in columns]
    if any(s == 0 for s in spreads):
        return None
    z = [[1.0] + [(v - m) / s for v, m, s in zip(row, means, spreads)] for row in edges]
    size = len(z[0])
    normal = [[sum(r[i] * r[j] for r in z) for j in range(size)] for i in range(size)]
    beta = solve(normal, [sum(r[i] * y for r, y in zip(z, margins)) for i in range(size)])
    fitted = [sum(b * v for b, v in zip(beta, r)) for r in z]
    centre = statistics.mean(margins)
    r2 = 1 - sum((y - f) ** 2 for y, f in zip(margins, fitted)) / sum((y - centre) ** 2 for y in margins)
    points = {k: abs(b) for k, b in zip(keys, beta[1:])}
    total = sum(points.values())
    return {
        "games": len(margins),
        "points_per_edge": {k: round(v, 1) for k, v in points.items()},
        "share_pct": {k: round(100 * v / total, 1) for k, v in points.items()},
        "glass_edge_in_share_points": round(100 * spreads[2], 1),
        "r2": round(r2, 2),
    }


def correlation(xs: list[float], ys: list[float]) -> float | None:
    try:
        return round(statistics.correlation(xs, ys), 2) + 0.0     # + 0.0 turns -0.0 into 0.0
    except statistics.StatisticsError:
        return None


def compute(db: Path, first: str | None = None, last: str | None = None) -> dict:
    import duckdb

    from on_off import TEAM_NAMES

    con = duckdb.connect(str(db), read_only=True)
    try:
        low, high = con.execute("SELECT CAST(min(game_date) AS VARCHAR), CAST(max(game_date) AS VARCHAR) FROM games").fetchone()
        first, last = first or low, last or high
        window = {"first": first, "last": last}
        span = "g.game_date BETWEEN CAST($first AS DATE) AND CAST($last AS DATE)"
        sides = {g: {h: a, a: h} for g, h, a in con.execute(f"SELECT g.game_id, g.home_team, g.away_team FROM games g WHERE {span}", window).fetchall()}

        columns = ["game_id", "team", "is_home", "won", "margin", "fgm", "fga", "threes", "three_attempts", "ftm", "fta", "orb", "tov", "fouls", "points",
                   "second_chance", "fastbreak", "opp_drb", "opp_tov", "opp_fastbreak"]
        rows = [dict(zip(columns, r)) for r in con.execute(
            f"""SELECT a.game_id, a.team, a.is_home, a.won, a.points - a.opponent_points, a.field_goals_made, a.field_goal_attempts, a.threes_made, a.three_attempts,
                       a.free_throws_made, a.free_throw_attempts, a.offensive_rebounds, a.turnovers, a.fouls, a.points, a.second_chance_points, a.fastbreak_points,
                       o.defensive_rebounds, o.turnovers, o.fastbreak_points
                FROM team_game a JOIN team_game o ON o.game_id = a.game_id AND o.team = a.opponent JOIN games g ON g.game_id = a.game_id
                WHERE {span} ORDER BY a.game_id, a.team""", window).fetchall()]

        plays: dict[str, list[Play]] = defaultdict(list)
        for game_id, *rest in con.execute(
            f"""SELECT e.game_id, e.team, e.action_type, e.sub_type, coalesce(e.made, false), coalesce(e.points, 0), coalesce(e.fastbreak, false),
                       (e.person_id IS NULL OR e.person_id = 0)
                FROM events e JOIN games g USING (game_id)
                WHERE {span} AND e.action_type IN ('2pt', '3pt', 'freethrow', 'rebound', 'turnover', 'period', 'timeout', 'jumpball')
                ORDER BY e.game_id, e.order_number""", window).fetchall():
            plays[game_id].append(Play(*rest))

        fastbreak_points, fastbreak_from_turnovers = con.execute(
            f"""SELECT coalesce(sum(e.points) FILTER (WHERE e.fastbreak), 0), coalesce(sum(e.points) FILTER (WHERE e.fastbreak AND e.from_turnover), 0)
                FROM events e JOIN games g USING (game_id) WHERE {span}""", window).fetchone()

        shots = {}
        for second, n, made, points, rim, rim_made, threes, threes_made in con.execute(
            f"""SELECT coalesce(s.second_chance, false), count(*), sum(s.made::INT), sum(s.points),
                       sum((s.shot_type = '2pt' AND s.shot_distance < 4)::INT), sum((s.made AND s.shot_type = '2pt' AND s.shot_distance < 4)::INT),
                       sum((s.shot_type = '3pt')::INT), sum((s.made AND s.shot_type = '3pt')::INT)
                FROM shots s JOIN games g USING (game_id) WHERE {span} GROUP BY 1""", window).fetchall():
            shots["second_chance" if second else "other"] = {
                "shots": n, "made_pct": round(100 * made / n, 1), "points_per_shot": round(points / n, 2),
                "rim_share_pct": round(100 * rim / n, 1), "rim_made_pct": round(100 * rim_made / rim, 1) if rim else None,
                "three_share_pct": round(100 * threes / n, 1), "three_made_pct": round(100 * threes_made / threes, 1) if threes else None,
            }
    finally:
        con.close()

    games: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        row["m"] = measures(row)
        games[row["game_id"]].append(row)
    usable = [r for r in rows if r["m"]]

    # --- what a board is worth, and what follows a lost rebound
    chances = [0, 0, 0]
    conceded: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    conceded_in_game: dict[tuple[str, str], list[int]] = {}
    for game_id, sequence in plays.items():
        chances = [a + b for a, b in zip(chances, second_chances(sequence))]
        for team, numbers in run_outs(sequence, sides.get(game_id, {})).items():
            conceded[team] = [a + b for a, b in zip(conceded[team], numbers)]
            conceded_in_game[(game_id, team)] = numbers

    total = lambda key, subset=None: sum(r[key] for r in (usable if subset is None else subset))
    team_games = len(usable)
    result: dict = {"from": first, "through": last, "games": len(sides)}
    if not team_games:
        return result | {"note": "no game in this window has the box-score numbers this needs"}

    possessions = total("fga") - total("orb") + total("tov") + 0.44 * total("fta")
    result["league"] = {
        "team_games": team_games,
        "offensive_rebounds_per_game": round(total("orb") / team_games, 1),
        "share_pct": round(100 * total("orb") / (total("orb") + total("opp_drb")), 1),
        "points_per_possession": round(total("points") / possessions, 2),
        "second_chance_points_per_game": round(total("second_chance") / team_games, 1),
        "fastbreak_points_per_game": round(total("fastbreak") / team_games, 1),
        "three_attempts_per_game": round(total("three_attempts") / team_games, 1),
        "fouls_per_game": round(total("fouls") / team_games, 1),
    }
    result["worth"] = {
        "possessions": chances[0], "rebounds": chances[1], "points": chances[2],
        "points_per_rebound": round(chances[2] / chances[1], 2) if chances[1] else None,
        "points_per_possession": round(chances[2] / chances[0], 2) if chances[0] else None,
        "shots": shots,
    }

    # --- teams, and the league split into thirds by the share of misses they rebound
    by_team: dict[str, list[dict]] = defaultdict(list)
    for r in usable:
        by_team[r["team"]].append(r)

    def summary(members: list[str]) -> dict:
        mine = [r for t in members for r in by_team[t]]
        lost = [sum(conceded[t][i] for t in members) for i in range(3)]
        wins = sum(bool(r["won"]) for r in mine)
        return {
            "share_pct": round(100 * total("orb", mine) / (total("orb", mine) + total("opp_drb", mine)), 1),
            "offensive_rebounds_per_game": round(total("orb", mine) / len(mine), 1),
            "wins": wins, "losses": len(mine) - wins,
            "margin": round(total("margin", mine) / len(mine), 1),
            "opp_fastbreak_per_game": round(total("opp_fastbreak", mine) / len(mine), 1),
            "chance_pct": round(100 * lost[1] / lost[0], 1) if lost[0] else None,
            "points_per_100": round(100 * lost[2] / lost[0], 1) if lost[0] else None,
        }

    exact = {t: total("orb", v) / (total("orb", v) + total("opp_drb", v)) for t, v in by_team.items()}
    order = sorted(by_team, key=lambda t: (-exact[t], t))
    result["teams"] = [{"team": t, "name": TEAM_NAMES.get(t, t), "rank": i} | summary([t]) for i, t in enumerate(order, 1)]

    lost = [sum(v[i] for v in conceded.values()) for i in range(3)]
    cost = {
        "defensive_rebounds": lost[0], "chances": lost[1], "points": lost[2],
        "chance_pct": round(100 * lost[1] / lost[0], 1) if lost[0] else None,
        "points_per_100": round(100 * lost[2] / lost[0], 1) if lost[0] else None,
        "fastbreak_points": fastbreak_points,
        "fastbreak_points_in_box_scores": total("fastbreak"),
        "after_rebound_pct": round(100 * lost[2] / fastbreak_points, 1) if fastbreak_points else None,
        "after_turnover_pct": round(100 * fastbreak_from_turnovers / fastbreak_points, 1) if fastbreak_points else None,
    }
    if len(order) >= 3:
        cut = len(order) // 3
        groups = [("top", order[:cut]), ("middle", order[cut:len(order) - cut]), ("bottom", order[len(order) - cut:])]
        cost["thirds"] = [{"group": name, "teams": len(members)} | summary(members) for name, members in groups]

    rate = lambda t: conceded[t][2] / conceded[t][0] if conceded[t][0] else None
    rated = [t for t in order if rate(t) is not None]
    per_game = {t: summary([t]) for t in order}
    cost["across_teams"] = {
        "share_and_points_per_100": correlation([exact[t] for t in rated], [rate(t) for t in rated]),
        "share_and_opp_fastbreak_per_game": correlation([exact[t] for t in order], [per_game[t]["opp_fastbreak_per_game"] for t in order]),
    }
    own, theirs = [], []                                        # each team's games against its own average
    for t, mine in by_team.items():
        pairs = [(r["m"]["glass"], 100 * c[2] / c[0]) for r in mine if (c := conceded_in_game.get((r["game_id"], t))) and c[0]]
        if len(pairs) > 1:
            mean_share, mean_rate = statistics.mean(p[0] for p in pairs), statistics.mean(p[1] for p in pairs)
            own += [p[0] - mean_share for p in pairs]
            theirs += [p[1] - mean_rate for p in pairs]
    cost["within_teams"] = {"team_games": len(own), "share_and_points_per_100": correlation(own, theirs)}
    result["cost"] = cost

    # --- does it decide games
    table = who_won(games)
    both = {"won": 0, "of": 0}
    split = {"glass_won": 0, "of": 0}
    for pair in games.values():
        if len(pair) != 2 or any(k not in p["m"] for p in pair for k in ("shooting", "glass")):
            continue
        if pair[0]["m"]["shooting"] == pair[1]["m"]["shooting"] or pair[0]["m"]["glass"] == pair[1]["m"]["glass"]:
            continue
        shooter = max(pair, key=lambda p: p["m"]["shooting"])
        boarder = max(pair, key=lambda p: p["m"]["glass"])
        if shooter is boarder:
            both["of"] += 1
            both["won"] += bool(shooter["won"])
        else:
            split["of"] += 1
            split["glass_won"] += bool(boarder["won"])
    split["shooting_won"] = split["of"] - split["glass_won"]

    def side(won: bool) -> dict:                                 # missed shots are where offensive rebounds come from
        mine = [r for r in usable if bool(r["won"]) == won]
        return {"missed_shots_per_game": round((total("fga", mine) - total("fgm", mine)) / len(mine), 1),
                "offensive_rebounds_per_game": round(total("orb", mine) / len(mine), 1)} if mine else {}

    result["decides"] = {
        "factors": table, "same_team_won_both": both, "split": split, "winners": side(True), "losers": side(False), "weights": weights(games),
        "across_teams": {
            "share_and_margin": correlation([exact[t] for t in order], [per_game[t]["margin"] for t in order]),
            "count_and_margin": correlation([per_game[t]["offensive_rebounds_per_game"] for t in order], [per_game[t]["margin"] for t in order]),
        },
    }
    return result


def season_games(payload: dict) -> dict[str, list[dict]]:
    """One season's game log as two rows per finished game, in the shape measures() reads."""
    rows: list[dict] = []
    for result in payload.get("resultSets", []):
        if result.get("name") == "LeagueGameLog":
            rows = [dict(zip(result["headers"], row)) for row in result["rowSet"]]
    by_game: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_game[row["GAME_ID"]].append(row)

    def side(game_id: str, me: dict, them: dict) -> dict:
        row = {
            "game_id": game_id, "team": me["TEAM_ABBREVIATION"], "date": str(me["GAME_DATE"])[:10], "is_home": " vs. " in (me.get("MATCHUP") or ""),
            "won": me["WL"] == "W", "margin": me["PTS"] - them["PTS"], "fgm": me["FGM"], "fga": me["FGA"], "threes": me["FG3M"], "three_attempts": me["FG3A"],
            "ftm": me["FTM"], "fta": me["FTA"], "orb": me["OREB"], "tov": me["TOV"], "fouls": me["PF"], "points": me["PTS"],
            "opp_drb": them["DREB"], "opp_tov": them["TOV"],
        }
        return row | {"m": measures(row)}

    games = {}
    for game_id, pair in by_game.items():
        if len(pair) == 2 and all(p.get("WL") in ("W", "L") for p in pair):       # both teams' rows, and the game is final
            games[game_id] = [side(game_id, pair[0], pair[1]), side(game_id, pair[1], pair[0])]
    return games


def season_result(games: dict[str, list[dict]], with_teams: bool = False) -> dict:
    """Who wins, from one season's box scores."""
    rows = [r for pair in games.values() for r in pair if r["m"]]
    if not rows:
        return {"games": 0}
    total = lambda key, subset=None: sum(r[key] for r in (rows if subset is None else subset))
    possessions = total("fga") - total("orb") + total("tov") + 0.44 * total("fta")

    both, split = {"won": 0, "of": 0}, {"glass_won": 0, "of": 0}
    for pair in games.values():
        if any(k not in p["m"] for p in pair for k in ("shooting", "glass")):
            continue
        if pair[0]["m"]["shooting"] == pair[1]["m"]["shooting"] or pair[0]["m"]["glass"] == pair[1]["m"]["glass"]:
            continue
        shooter = max(pair, key=lambda p: p["m"]["shooting"])
        boarder = max(pair, key=lambda p: p["m"]["glass"])
        if shooter is boarder:
            both["of"] += 1
            both["won"] += bool(shooter["won"])
        else:
            split["of"] += 1
            split["glass_won"] += bool(boarder["won"])
    split["shooting_won"] = split["of"] - split["glass_won"]

    def side(won: bool) -> dict:
        mine = [r for r in rows if bool(r["won"]) == won]
        return {"missed_shots_per_game": round((total("fga", mine) - total("fgm", mine)) / len(mine), 1),
                "offensive_rebounds_per_game": round(total("orb", mine) / len(mine), 1)} if mine else {}

    result = {
        "games": len(games), "from": min(r["date"] for r in rows), "through": max(r["date"] for r in rows),
        "league": {
            "team_games": len(rows),
            "offensive_rebounds_per_game": round(total("orb") / len(rows), 1),
            "share_pct": round(100 * total("orb") / (total("orb") + total("opp_drb")), 1),
            "points_per_possession": round(total("points") / possessions, 2),
            "three_attempts_per_game": round(total("three_attempts") / len(rows), 1),
            "fouls_per_game": round(total("fouls") / len(rows), 1),
        },
        "decides": {"factors": who_won(games), "same_team_won_both": both, "split": split, "winners": side(True), "losers": side(False), "weights": weights(games)},
    }
    if with_teams:
        from on_off import TEAM_NAMES

        by_team: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            by_team[r["team"]].append(r)
        exact = {t: total("orb", v) / (total("orb", v) + total("opp_drb", v)) for t, v in by_team.items()}
        result["teams"] = []
        for rank, t in enumerate(sorted(by_team, key=lambda t: (-exact[t], t)), 1):
            mine = by_team[t]
            wins = sum(bool(r["won"]) for r in mine)
            result["teams"].append({
                "team": t, "name": TEAM_NAMES.get(t, t), "rank": rank, "share_pct": round(100 * exact[t], 1),
                "offensive_rebounds_per_game": round(total("orb", mine) / len(mine), 1),
                "wins": wins, "losses": len(mine) - wins, "margin": round(total("margin", mine) / len(mine), 1),
            })
    return result


def seasons(raw_dir: Path) -> dict:
    """Every season saved by pull_seasons.py, oldest first. The newest one also lists its teams."""
    files = sorted((raw_dir / "gamelog" / "regular").glob("*.json"))
    found = []
    for path in files:
        games = season_games(json.loads(path.read_text(encoding="utf-8")))
        found.append({"season": path.stem} | season_result(games, with_teams=path is files[-1]))
    return {"seasons": found}


def differences(saved, fresh, where: str = "") -> list[str]:
    """Every place a fresh run differs from a saved result. Empty when they agree."""
    if isinstance(saved, dict) and isinstance(fresh, dict):
        return [line for key in sorted(set(saved) | set(fresh)) for line in differences(saved.get(key), fresh.get(key), f"{where}.{key}" if where else key)]
    if isinstance(saved, list) and isinstance(fresh, list) and len(saved) == len(fresh):
        return [line for i, (a, b) in enumerate(zip(saved, fresh)) for line in differences(a, b, f"{where}[{i}]")]
    return [] if saved == fresh else [f"{where}: saved {saved!r}, now {fresh!r}"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offensive rebounding: what a board is worth, what crashing costs, and whether it decides games.")
    parser.add_argument("--from", dest="first", help="first game date to include, for example 2026-11-14 (default: the earliest in the warehouse)")
    parser.add_argument("--through", dest="last", help="last game date to include (default: the latest in the warehouse)")
    parser.add_argument("--json", action="store_true", help="print the result as JSON")
    parser.add_argument("--check", metavar="FILE", help="compute the same window as this saved result and report any difference")
    parser.add_argument("--db", default=str(ROOT / "data" / "warehouse.duckdb"), help="database file (default data/warehouse.duckdb)")
    parser.add_argument("--seasons", action="store_true", help="read the game logs saved by pull_seasons.py instead of the warehouse: whole seasons, box scores only")
    parser.add_argument("--raw", default=str(ROOT / "data" / "raw"), help="folder the game logs are under (default data/raw)")
    parser.add_argument("--save", metavar="FILE", help="with --seasons, also write the result to this file as JSON")
    args = parser.parse_args(argv)

    if args.seasons:
        result = seasons(Path(args.raw))
        if not result["seasons"]:
            print(f"No game logs under {Path(args.raw) / 'gamelog' / 'regular'}. Pull them with: python pipeline/pull_seasons.py --first 2016")
            return 1
        if args.save:
            Path(args.save).parent.mkdir(parents=True, exist_ok=True)
            Path(args.save).write_text(json.dumps(result, indent=1), encoding="utf-8")
        if args.json:
            print(json.dumps(result, indent=1))
            return 0
        print("Whole regular seasons, from the box scores. 'Won' is how often the team that was better at one thing won the game.")
        print(f"{'season':8} {'games':>5} {'through':10} {'off reb':>7} {'share':>6}  {'more boards':>12}  {'glass won':>9}  {'shooting won':>12}  {'glass weight':>12}")
        for s in result["seasons"]:
            if not s["games"]:
                print(f"{s['season']:8} {0:>5}")
                continue
            f = {row["key"]: row for row in s["decides"]["factors"]}
            weight = s["decides"]["weights"]
            print(f"{s['season']:8} {s['games']:>5} {s['through']:10} {s['league']['offensive_rebounds_per_game']:>7} {s['league']['share_pct']:>5}%  "
                  f"{str(f['count']['won']) + '-' + str(f['count']['of'] - f['count']['won']):>12}  {f['glass']['pct']:>8}%  {f['shooting']['pct']:>11}%  "
                  f"{(str(weight['share_pct']['glass']) + '%') if weight else '':>12}")
        if args.save:
            print(f"Saved to {args.save}.")
        return 0

    db = Path(args.db)
    if not db.exists():
        print(f"No warehouse at {db}. Build it with: python pipeline/load_games.py")
        return 1

    if args.check:
        saved = json.loads(Path(args.check).read_text(encoding="utf-8"))
        fresh = compute(db, saved["from"], saved["through"])
        found = differences(saved, fresh)
        for line in found[:40]:
            print("differs", line)
        print(f"{args.check}: {'matches the warehouse' if not found else str(len(found)) + ' difference(s)'} ({fresh['games']} games, {fresh['from']} to {fresh['through']}).")
        return 1 if found else 0

    result = compute(db, args.first, args.last)
    if args.json:
        print(json.dumps(result, indent=1))
        return 0
    if "league" not in result:
        print(f"Games of {result['from']} to {result['through']}: {result['games']}. {result.get('note', '')}")
        return 1
    league, worth, cost, decides = result["league"], result["worth"], result["cost"], result["decides"]
    print(f"Games of {result['from']} to {result['through']}: {result['games']} in all.")
    print(f"Teams get {league['offensive_rebounds_per_game']} offensive rebounds a game, {league['share_pct']}% of their own misses.")
    print(f"A board is worth {worth['points_per_rebound']} points ({worth['points']} points after {worth['rebounds']} rebounds). An average possession is worth {league['points_per_possession']}.")
    print(f"After a lost rebound the other team gets a fast-break chance {cost['chance_pct']}% of the time, for {cost['points_per_100']} points per 100 rebounds.")
    for third in cost.get("thirds", []):
        print(f"  {third['group']:<6} {third['teams']} teams on the glass: share {third['share_pct']}%, chance {third['chance_pct']}%, {third['points_per_100']} per 100, "
              f"{third['opp_fastbreak_per_game']} fast-break points allowed a game, record {third['wins']}-{third['losses']}")
    print("The team that was better at one thing, and how often it won the game:")
    for row in decides["factors"]:
        print(f"  {row['label']:<74} {row['won']} of {row['of']}" + (f" ({row['pct']}%)" if row["of"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
