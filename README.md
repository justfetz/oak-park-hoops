# Oak Park Hoops

Source for oakparkhoops.com: NBA questions answered with data, and a free youth basketball curriculum.

## Layout

- `site/` is the static site Netlify publishes. Plain HTML, CSS and JavaScript. There is no build step.
- `site/data/` holds the data files the pages read. The pipeline writes them; do not edit them by hand.
- `site/visuals/` holds standalone d3 pages (Twenty Rings, The Answer). Each keeps its own styles, data and credits.
- `pipeline/` holds the scripts that load data and publish `site/data/`.
- `evals/` holds the golden questions and the script that scores a text-to-SQL system against them.
- `sql/` will hold the MotherDuck models.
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

`pipeline/pull_games.py` saves each finished game's raw play-by-play and box score under `data/raw/`, which is not committed. Run it on a home computer: the NBA's servers do not answer cloud machines. On Windows:

```
py -m venv .venv
.venv\Scripts\activate
pip install -r pipeline\requirements.txt
python pipeline\pull_games.py --limit 3 --inspect
```

The last line pulls the three most recent games and prints their shape. Without `--limit` it pulls every finished game not saved yet, and it can be stopped and run again.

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
