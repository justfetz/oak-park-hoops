"""Check the static site against the snapshot before it is deployed.

Run from the repository root:

    python pipeline/check_site.py pipeline/snapshots/team_defense_2026-12-26.csv

It fails if any of these is false:

1. Every decimal number printed in a page's text exists in the snapshot,
   is an average of the 30 team values, or exists in one of the saved result
   files (pipeline/snapshots/on_off_*.json, resolutions_*.json and glass_*.json).
2. The rank claims finding No. 1 makes still hold in the snapshot.
3. Nothing the redesign removed has come back.
4. Every internal link and asset path points at a file that exists.
5. Every card on the resolutions page says what the newest saved result says:
   the team, its resolution, its number, its rank and the average.
6. On the offensive-rebounding finding, every two-decimal number and every
   "N of M" count exists in the saved result.

The answers on Ask the data are not read here. They come from site/data/,
which the workflow regenerates and compares separately.
"""

from __future__ import annotations

import csv
import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"

SHARES = ("opp_share_of_shots_from_three", "opp_share_of_shots_at_rim", "opp_fg_pct_at_rim")
PER_GAME = (
    "def_rating",
    "opp_paint_points_per_game",
    "opp_fastbreak_points_per_game",
    "opp_rim_attempts_per_game",
)
REMOVED = ("progress_report", "docs.google.com/forms")
# The career pages carry their own data files, not the snapshot.
CAREER_PAGES = ("visuals/range/", "visuals/paint/", "visuals/twenty-rings/", "visuals/the-answer/")
SNAPSHOTS = ROOT / "pipeline" / "snapshots"
GLASS_PAGE = "findings/offensive-rebounds.html"
# Sports Illustrated's figures for last season. The page quotes and credits them; they are not ours to check.
QUOTED = {GLASS_PAGE: {"11.4", "37.0", "19.9"}}


def allowed_numbers(rows: list[dict]) -> set[str]:
    ok: set[str] = set()
    for r in rows:
        ok.update(f"{float(r[k]) * 100:.1f}" for k in SHARES)
        ok.update(f"{float(r[k]):.1f}" for k in PER_GAME)
    n = len(rows)
    ok.update(f"{sum(float(r[k]) for r in rows) / n * 100:.1f}" for k in SHARES)
    ok.update(f"{sum(float(r[k]) for r in rows) / n:.1f}" for k in PER_GAME)
    return ok


def on_off_numbers() -> set[str]:
    """Every decimal in the committed on-floor and off-floor result files."""
    found: set[str] = set()

    def walk(node) -> None:
        if isinstance(node, dict):
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
        elif isinstance(node, float):
            found.add(f"{node:.1f}")

    for path in sorted(SNAPSHOTS.glob("on_off_*.json")):
        walk(json.loads(path.read_text(encoding="utf-8")))
    return found


def glass_result() -> tuple[set[str], set[tuple[int, int]]]:
    """Every decimal in the saved offensive-rebounding results, and every (won, of) pair of games."""
    numbers: set[str] = set()
    pairs: set[tuple[int, int]] = set()

    def walk(node) -> None:
        if isinstance(node, dict):
            if isinstance(node.get("of"), int):
                pairs.update((node[key], node["of"]) for key in ("won", "glass_won", "shooting_won") if key in node)
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
        elif isinstance(node, float):
            numbers.update((f"{abs(node):.1f}", f"{abs(node):.2f}"))      # the page's text is read without its minus signs

    for path in sorted(SNAPSHOTS.glob("glass_*.json")):
        walk(json.loads(path.read_text(encoding="utf-8")))
    return numbers, pairs


def resolution_numbers() -> set[str]:
    """Each team's number and the average beside it, from the saved resolutions results."""
    found: set[str] = set()
    for path in sorted(SNAPSHOTS.glob("resolutions_*.json")):
        for row in json.loads(path.read_text(encoding="utf-8"))["teams"]:
            found.update((f"{row['value']:.1f}", f"{row['league']:.1f}"))
    return found


def resolution_problems() -> list[str]:
    """Compare the cards on the resolutions page with the newest saved result."""
    from resolutions import CARD_LINE, RESOLUTION, ordinal

    page = SITE / "visuals" / "resolutions" / "index.html"
    saved = sorted(SNAPSHOTS.glob("resolutions_*.json"))
    if not page.exists():
        return []
    if not saved:
        return ["visuals/resolutions/index.html: no saved result in pipeline/snapshots/resolutions_*.json"]
    rows = json.loads(saved[-1].read_text(encoding="utf-8"))["teams"]
    cards = re.findall(r'<li class="res-card[^>]*>(.*?)</li>', page.read_text(encoding="utf-8"), flags=re.S)
    texts = [" ".join(html.unescape(re.sub(r"<[^>]+>", " ", card)).split()) for card in cards]
    problems = []
    if len(texts) != len(rows):
        problems.append(f"visuals/resolutions/index.html: {len(texts)} cards, {len(rows)} teams in {saved[-1].name}")
    for row in rows:
        percent = "%" if row["metric"].endswith("_pct") else ""
        want = [
            row["name"],
            RESOLUTION[row["metric"]],
            CARD_LINE[row["metric"]].format(v=f"{row['value']:.1f}"),
            f"{ordinal(row['rank'])} of {len(rows)}",
            f"Average team: {row['league']:.1f}{percent}",
        ]
        mine = [text for text in texts if text.startswith(row["name"] + " ")]
        if len(mine) != 1:
            problems.append(f"visuals/resolutions/index.html: {len(mine)} cards for {row['name']}")
        else:
            problems.extend(f"visuals/resolutions/index.html: {row['name']}'s card does not say {piece!r}" for piece in want if piece not in mine[0])
    return problems


def rank(rows: list[dict], column: str, team: str, highest_first: bool) -> int:
    values = sorted({float(r[column]) for r in rows}, reverse=highest_first)
    mine = next(float(r[column]) for r in rows if r["team"] == team)
    return values.index(mine) + 1


def finding_1_claims(rows: list[dict]) -> dict[str, bool]:
    by_team = {r["team"]: r for r in rows}
    return {
        "Chicago allows the lowest share of threes": rank(rows, SHARES[0], "Chicago Bulls", False) == 1,
        "Chicago allows the highest share at the rim": rank(rows, SHARES[1], "Chicago Bulls", True) == 1,
        "Philadelphia is second in share at the rim": rank(rows, SHARES[1], "Philadelphia 76ers", True) == 2,
        "Chicago allows the most paint points": rank(rows, PER_GAME[1], "Chicago Bulls", True) == 1,
        "Chicago is third in fast-break points allowed": rank(rows, PER_GAME[2], "Chicago Bulls", True) == 3,
        "Boston allows the highest share of threes": rank(rows, SHARES[0], "Boston Celtics", True) == 1,
        "Ranks: Minnesota 3, San Antonio 1, Boston 2, Chicago 26": [
            by_team[t]["def_rating_rank"]
            for t in ("Minnesota Timberwolves", "San Antonio Spurs", "Boston Celtics", "Chicago Bulls")
        ]
        == ["3", "1", "2", "26"],
        "Chicago's rank of 26 is a tie": sum(r["def_rating_rank"] == "26" for r in rows) == 2,
    }


def main(snapshot_csv: str) -> int:
    with open(snapshot_csv, newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    glass_numbers, glass_pairs = glass_result()
    ok_numbers = allowed_numbers(rows) | on_off_numbers() | resolution_numbers() | glass_numbers
    problems: list[str] = []
    pages = sorted(SITE.rglob("*.html"))

    for page in pages:
        source = page.read_text(encoding="utf-8")
        name = page.relative_to(SITE).as_posix()

        text = html.unescape(re.sub(r"<script.*?</script>|<[^>]+>", " ", source, flags=re.S))
        for match in ([] if name.startswith(CAREER_PAGES) else re.finditer(r"(?<![\w.])(\d{1,3}\.\d)(?!\d)", text)):
            if match.group(1) not in ok_numbers | QUOTED.get(name, set()):
                near = text[max(0, match.start() - 40) : match.end() + 20].strip()
                problems.append(f"{name}: {match.group(1)} is not in the snapshot (near: {near!r})")
        if name == GLASS_PAGE:
            for number in re.findall(r"(?<![\w.])(\d{1,3}\.\d\d)(?!\d)", text):
                if number not in glass_numbers:
                    problems.append(f"{name}: {number} is not in the saved offensive-rebounding result")
            for won, of in re.findall(r"(?<![\w.,])(\d[\d,]*) of (\d[\d,]*)(?![\w.,]\d)", text):
                if (int(won.replace(",", "")), int(of.replace(",", ""))) not in glass_pairs:
                    problems.append(f"{name}: '{won} of {of}' is not in the saved offensive-rebounding result")

        for target in re.findall(r'(?:href|src)="([^"#]+)(?:#[^"]*)?"', source):
            if target.startswith(("http://", "https://", "//", "data:", "mailto:")):
                continue
            if not (page.parent / target).exists():
                problems.append(f"{name}: {target} does not exist")

    for path in SITE.rglob("*"):
        if path.suffix in (".html", ".js", ".css"):
            body = path.read_text(encoding="utf-8")
            problems.extend(
                f"{path.relative_to(SITE).as_posix()}: contains removed content {term!r}"
                for term in REMOVED
                if term in body
            )

    problems.extend(f"finding No. 1: no longer true: {claim}" for claim, holds in finding_1_claims(rows).items() if not holds)
    problems.extend(resolution_problems())

    for line in problems:
        print("FAIL", line)
    print(f"checked {len(pages)} pages against {len(rows)} teams: {'ok' if not problems else str(len(problems)) + ' problem(s)'}")
    return 1 if problems else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    raise SystemExit(main(sys.argv[1]))
