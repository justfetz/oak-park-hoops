# Oak Park Hoops

Source for oakparkhoops.com: NBA questions answered with data, and a free youth basketball curriculum.

## Layout

- `site/` is the static site Netlify publishes. Plain HTML, CSS and JavaScript. There is no build step.
- `site/data/` holds the data files the pages read. The pipeline writes them; do not edit them by hand.
- `site/visuals/` holds the visual pages. The career pages (Range, Paint, Twenty Rings, The Answer) are standalone d3 pages that keep their own styles, data and credits. Resolutions uses the site's own styles.
- `pipeline/` holds the scripts that pull games, build the local warehouse and publish `site/data/`.
- `evals/` holds the golden questions and the script that scores a text-to-SQL system against them.
- `docs/` will hold the metric definitions.

## Deploy

Netlify publishes `site/` from the `main` branch (see `netlify.toml`). There is no build command. Once the Netlify project is linked to this repository, merging a pull request into `main` deploys the site, and each pull request gets a preview.

The Checks workflow runs on every pull request and on `main`. It regenerates `site/data/` from the snapshot and fails if the committed files differ, then checks every page against the snapshot and every internal link.

## Publish the site data

```
pip install duckdb
python pipeline/publish_site_data.py pipeline/snapshots/team_defense_2026-12-26.csv
```

The script prints column sums for the snapshot. Compare them with the same sums in the warehouse before committing.

## Pull NBA games

`pipeline/pull_games.py` saves each finished game's raw play-by-play and box score under `data/raw/`, which is not committed. Run it on a home computer: the NBA's servers do not answer cloud machines. On Windows, set up once:

```
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r pipeline\requirements.txt
```

Then pull:

```
.venv\Scripts\python pipeline\pull_games.py --limit 3 --inspect
.venv\Scripts\python pipeline\pull_games.py --team GSW WAS
.venv\Scripts\python pipeline\pull_games.py
```

The first line pulls the three most recent games and prints their shape. The second pulls only games involving the named teams. The third pulls every finished game not saved yet. Any of them can be stopped and run again.

These files are for private use on one computer. NBA.com's terms of use (section 9, read December 30, 2026) allow its statistics for news reporting or private, non-commercial purposes with credit to NBA.com, and do not allow a website that keeps a comprehensive, regularly updated database of them without the NBA's consent. A number quoted in a finding, credited to NBA.com, reads as the first kind. A public page that queries these games reads as the second, and waits on that consent or on a different source. This is a plain reading of the terms, not legal advice: read section 9 at nba.com/termsofuse before relying on it.

## The local warehouse

`pipeline/load_games.py` rebuilds `data/warehouse.duckdb` from everything under `data/raw/`. DuckDB is a free, open-source database that lives in that one file. No network is used.

```
.venv\Scripts\python pipeline\load_games.py
.venv\Scripts\python pipeline\ask.py --tables
.venv\Scripts\python pipeline\ask.py "SELECT team, sum(points) AS points FROM events WHERE team IS NOT NULL GROUP BY team ORDER BY points DESC"
```

| Table | One row per |
|---|---|
| `games` | game |
| `team_game` | team per game, from the box score |
| `player_game` | player per game, including players who sat out and why |
| `events` | play-by-play event, with shot distance, court position and paint, fast-break, second-chance and off-turnover tags |
| `shots` | field-goal attempt (a view over `events`) |
| `pulls` | raw file saved |
| `checks` | total rebuilt from events and compared with the box score |
| `stints` | stretch a player spent on the floor, rebuilt from substitutions |
| `player_checks` | player per game: floor time and plus-minus rebuilt from stints, compared with the box score |

Every load rebuilds the file from the raw games, so a game pulled again replaces its old rows. The load prints how many event totals match the box scores; a difference is listed by game and team. It also prints how many players' floor time and plus-minus, rebuilt from substitutions, match the box score. `ask.py` opens the file read-only.

`pipeline/on_off.py` compares a team with one player on the floor and off it. Finding No. 3 is this command, and its output is saved as `pipeline/snapshots/on_off_davis_green_2026-12-29.json`, which the site check compares the page against:

```
.venv\Scripts\python pipeline\on_off.py 203076:WAS 203110:GSW --from 2026-11-14 --through 2026-12-29 --games 20
```

For a query window in the browser, with the tables listed on the left, run `.venv\Scripts\python pipeline\browse.py`. It opens DuckDB's built-in UI with the warehouse attached read-only as `nba`.

## The Curry visual

`site/visuals/range/` draws every three Stephen Curry has taken, from the NBA's shot charts. To refresh its data on a home computer:

```
.venv\Scripts\python pipeline\pull_shots.py 201939 --first 2009
.venv\Scripts\python pipeline\build_threes.py 201939 --out site\visuals\range\data.js
```

The first line pulls each season's shots with court coordinates into `data/raw/shots/`. The second keeps the threes, puts them in the order they were taken and writes the file the page reads.

`site/visuals/paint/` is the companion for Shaquille O'Neal: every shot from 1996-97 on, his free throws by season, and both players on one court. Its data was built once, since he is retired:

```
.venv\Scripts\python pipeline\pull_shots.py 406 --first 1996 --last 2010
.venv\Scripts\python pipeline\build_threes.py 406 --all-shots --var PAINT_DATA --out site\visuals\paint\data.js
```

## The resolutions page

`site/visuals/resolutions/` gives each team the one stat out of ten where it sits furthest on the wrong side of the league average. `pipeline/resolutions.py` picks them from the local warehouse. The result for the games of November 14 to December 29, 2026 is saved as `pipeline/snapshots/resolutions_2026-12-29.json`, and the site check compares every card on the page with that file.

```
.venv\Scripts\python pipeline\resolutions.py
.venv\Scripts\python pipeline\resolutions.py --check pipeline\snapshots\resolutions_2026-12-29.json
```

The first line prints the resolutions for every game in the warehouse. The second computes the same window as the saved file and says whether the two agree.

The saved file came from this query, run on January 1, 2027 against the 304 games in the store. On January 2 the script as packaged here was run against the same games with `--check`, and it matches.

## The offensive-rebounding finding

`site/findings/offensive-rebounds.html` is finding No. 4: what an offensive rebound is worth, what crashing the glass costs in transition, and whether winning the glass decides games. `pipeline/glass.py` makes its numbers from the local warehouse. The result for the games of November 14 to December 29, 2026 is saved as `pipeline/snapshots/glass_2026-12-29.json`, and the site check compares the page's numbers and its "N of M" counts with that file.

```
.venv\Scripts\python pipeline\glass.py
.venv\Scripts\python pipeline\glass.py --check pipeline\snapshots\glass_2026-12-29.json
```

The first line prints the result for every game in the warehouse. The second computes the same window as the saved file and says whether the two agree. The saved file was made by this script on January 2, 2027.

Second chances and fast-break chances are read from the play-by-play one event at a time; the rules are in the script's docstrings and worked by hand in `pipeline/test_load_games.py`. Last season's league figures on the page are quoted from Sports Illustrated and credited there.

### Whole seasons

The warehouse holds only the games the live play-by-play feed still serves. The NBA's game log has every team's box-score line for every game of a season, in one request per season:

```
.venv\Scripts\python pipeline\pull_seasons.py --first 2016
.venv\Scripts\python pipeline\glass.py --seasons --save data\derived\glass_seasons.json
```

The first line saves one file per season under `data/raw/gamelog/regular/` (2016-17 to now; the current season is pulled again each run). The second prints, for each season, how often the team that was better at one thing won the game, and saves the full result. Game logs have box scores only: no fast-break or second-chance points and no play-by-play. So whole seasons answer who wins, and the warehouse answers what a board is worth and what crashing costs.

## Golden evals

`evals/golden_questions.json` holds ten questions that each have one right answer in the snapshot, with the hand-written SQL that computes it. `evals/run_golden.py` scores any text-to-SQL system against them: save the SQL the system wrote for each question under `evals/generated/`, run the script, and it writes pass or fail per question to `evals/results/`.

```
python evals/run_golden.py pipeline/snapshots/team_defense_2026-12-26.csv evals/generated/2026-12-29-prompt_sql.json evals/results/2026-12-29-prompt_sql.json
```

First run, December 29, 2026: MotherDuck's `prompt_sql`, given only the table and no extra instructions, passed 9 of 10. It missed the one question that needs the full team name ("Chicago Bulls", not "Chicago").

## Preview locally

```
python -m http.server 8000 --directory site
```

Then open http://localhost:8000.

## Rules

- This repository is public. Tokens live in environment variables and are never committed.
- No names or individual results for youth players, anywhere in the site.
- Every published number names its source and the date it runs through.
- No team logos.
