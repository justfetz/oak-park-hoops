// Published by pipeline/publish_site_data.py. Do not edit by hand.
window.OPH = window.OPH || {};
window.OPH.answers = {
 "season": "2026-27",
 "asOf": "2026-12-26",
 "table": "nba.main.team_defense_snapshot",
 "tableRows": 30,
 "sources": [
  {
   "name": "Basketball Reference",
   "covers": "shot shares, field-goal percentage at the rim, attempts, defensive rating"
  },
  {
   "name": "TeamRankings",
   "covers": "points in the paint, fast-break points"
  }
 ],
 "goldenChecks": {
  "run": 0,
  "planned": 10
 },
 "questions": [
  {
   "id": "most-rim-shots",
   "question": "Which defense allows the most shots at the rim?",
   "answer": "Chicago Bulls. Opponents take 31.2% of their shots within three feet, about 28.4 a game. Philadelphia 76ers is next at 28.9%.",
   "tags": "rim paint inside close layups dunks shots allowed bulls chicago",
   "columns": [
    {
     "key": "team",
     "label": "Team",
     "percent": false
    },
    {
     "key": "pct_of_shots_at_rim",
     "label": "Opp. shots at rim",
     "percent": true
    },
    {
     "key": "rim_attempts_per_game",
     "label": "Rim attempts / game",
     "percent": false
    }
   ],
   "rows": [
    [
     "Chicago Bulls",
     31.2,
     28.4
    ],
    [
     "Philadelphia 76ers",
     28.9,
     25.2
    ],
    [
     "Atlanta Hawks",
     28.3,
     24.6
    ],
    [
     "Brooklyn Nets",
     26.6,
     22.5
    ],
    [
     "Toronto Raptors",
     26.5,
     21.4
    ]
   ],
   "sql": "SELECT team,\n       round(opp_share_of_shots_at_rim * 100, 1) AS pct_of_shots_at_rim,\n       opp_rim_attempts_per_game AS rim_attempts_per_game\nFROM team_defense_snapshot\nORDER BY opp_share_of_shots_at_rim DESC\nLIMIT 5;"
  },
  {
   "id": "fewest-threes",
   "question": "Which defense allows the fewest threes?",
   "answer": "Chicago Bulls. Only 38.9% of opponent shots are threes. Minnesota Timberwolves (39.3%) and San Antonio Spurs (39.5%) are close behind.",
   "tags": "three threes 3pt perimeter arc shots allowed bulls chicago spurs timberwolves",
   "columns": [
    {
     "key": "team",
     "label": "Team",
     "percent": false
    },
    {
     "key": "pct_of_shots_from_three",
     "label": "Opp. shots from three",
     "percent": true
    },
    {
     "key": "def_rating_rank",
     "label": "Rank",
     "percent": false
    }
   ],
   "rows": [
    [
     "Chicago Bulls",
     38.9,
     26
    ],
    [
     "Minnesota Timberwolves",
     39.3,
     3
    ],
    [
     "San Antonio Spurs",
     39.5,
     1
    ],
    [
     "Detroit Pistons",
     40.0,
     8
    ],
    [
     "Phoenix Suns",
     40.4,
     24
    ]
   ],
   "sql": "SELECT team,\n       round(opp_share_of_shots_from_three * 100, 1) AS pct_of_shots_from_three,\n       def_rating_rank\nFROM team_defense_snapshot\nORDER BY opp_share_of_shots_from_three\nLIMIT 5;"
  },
  {
   "id": "most-paint-points",
   "question": "Which defenses give up the most points in the paint?",
   "answer": "Chicago Bulls, at 54.8 a game. Los Angeles Clippers is second at 50.9.",
   "tags": "paint points inside lane allowed bulls chicago clippers kings",
   "columns": [
    {
     "key": "team",
     "label": "Team",
     "percent": false
    },
    {
     "key": "paint_points_per_game",
     "label": "Paint points / game",
     "percent": false
    },
    {
     "key": "def_rating_rank",
     "label": "Rank",
     "percent": false
    }
   ],
   "rows": [
    [
     "Chicago Bulls",
     54.8,
     26
    ],
    [
     "Los Angeles Clippers",
     50.9,
     23
    ],
    [
     "Sacramento Kings",
     50.3,
     29
    ],
    [
     "Philadelphia 76ers",
     50.1,
     15
    ],
    [
     "New Orleans Pelicans",
     49.3,
     26
    ]
   ],
   "sql": "SELECT team,\n       opp_paint_points_per_game AS paint_points_per_game,\n       def_rating_rank\nFROM team_defense_snapshot\nORDER BY opp_paint_points_per_game DESC\nLIMIT 5;"
  },
  {
   "id": "hardest-at-the-rim",
   "question": "Which defense is hardest to score on at the rim?",
   "answer": "Portland Trail Blazers. Opponents make 61.1% of their shots within three feet. Minnesota Timberwolves (63.0%) and Oklahoma City Thunder (63.1%) follow.",
   "tags": "rim protection field goal percentage fg% finish contest blazers timberwolves thunder",
   "columns": [
    {
     "key": "team",
     "label": "Team",
     "percent": false
    },
    {
     "key": "fg_pct_at_rim",
     "label": "Opp. FG% at rim",
     "percent": true
    },
    {
     "key": "pct_of_shots_at_rim",
     "label": "Opp. shots at rim",
     "percent": true
    }
   ],
   "rows": [
    [
     "Portland Trail Blazers",
     61.1,
     22.5
    ],
    [
     "Minnesota Timberwolves",
     63.0,
     26.4
    ],
    [
     "Oklahoma City Thunder",
     63.1,
     23.0
    ],
    [
     "Miami Heat",
     65.2,
     21.8
    ],
    [
     "Indiana Pacers",
     65.4,
     21.5
    ]
   ],
   "sql": "SELECT team,\n       round(opp_fg_pct_at_rim * 100, 1) AS fg_pct_at_rim,\n       round(opp_share_of_shots_at_rim * 100, 1) AS pct_of_shots_at_rim\nFROM team_defense_snapshot\nORDER BY opp_fg_pct_at_rim\nLIMIT 5;"
  },
  {
   "id": "best-defenses",
   "question": "Which are the best defenses by rating?",
   "answer": "San Antonio Spurs, allowing 107.1 points per 100 possessions, then Boston Celtics (107.3) and Minnesota Timberwolves (109.1).",
   "tags": "best top defense defensive rating rank spurs celtics timberwolves grizzlies",
   "columns": [
    {
     "key": "team",
     "label": "Team",
     "percent": false
    },
    {
     "key": "def_rating",
     "label": "Def. rating",
     "percent": false
    },
    {
     "key": "def_rating_rank",
     "label": "Rank",
     "percent": false
    }
   ],
   "rows": [
    [
     "San Antonio Spurs",
     107.1,
     1
    ],
    [
     "Boston Celtics",
     107.3,
     2
    ],
    [
     "Minnesota Timberwolves",
     109.1,
     3
    ],
    [
     "Memphis Grizzlies",
     111.1,
     4
    ],
    [
     "Atlanta Hawks",
     111.4,
     5
    ],
    [
     "Portland Trail Blazers",
     111.4,
     5
    ]
   ],
   "sql": "SELECT team,\n       def_rating,\n       def_rating_rank\nFROM team_defense_snapshot\nWHERE def_rating_rank <= 5\nORDER BY def_rating, team;"
  },
  {
   "id": "threes-versus-rim",
   "question": "Do defenses that allow fewer threes allow more shots at the rim?",
   "answer": "Only loosely. Across 30 defenses the correlation between the two shares is -0.31. 9 teams allow fewer threes and fewer rim attempts than the average defense.",
   "tags": "three threes rim tradeoff trade-off correlation relationship league",
   "columns": [
    {
     "key": "correlation",
     "label": "Correlation",
     "percent": false
    },
    {
     "key": "teams",
     "label": "Teams",
     "percent": false
    },
    {
     "key": "below_average_on_both",
     "label": "Below average on both",
     "percent": false
    }
   ],
   "rows": [
    [
     -0.31,
     30,
     9
    ]
   ],
   "sql": "WITH league AS (\n  SELECT avg(opp_share_of_shots_from_three) AS avg_three,\n         avg(opp_share_of_shots_at_rim) AS avg_rim\n  FROM team_defense_snapshot\n)\nSELECT round(corr(opp_share_of_shots_from_three, opp_share_of_shots_at_rim), 2) AS correlation,\n       count(*) AS teams,\n       count(*) FILTER (\n         WHERE opp_share_of_shots_from_three < avg_three\n           AND opp_share_of_shots_at_rim < avg_rim\n       ) AS below_average_on_both\nFROM team_defense_snapshot, league;"
  },
  {
   "id": "most-fast-break-points",
   "question": "Which defenses allow the most fast-break points?",
   "answer": "Utah Jazz, at 17.5 a game, then New Orleans Pelicans (16.2) and Chicago Bulls (16.1).",
   "tags": "fast break fastbreak transition running points allowed jazz pelicans bulls",
   "columns": [
    {
     "key": "team",
     "label": "Team",
     "percent": false
    },
    {
     "key": "fastbreak_points_per_game",
     "label": "Fast-break points / game",
     "percent": false
    },
    {
     "key": "def_rating_rank",
     "label": "Rank",
     "percent": false
    }
   ],
   "rows": [
    [
     "Utah Jazz",
     17.5,
     21
    ],
    [
     "New Orleans Pelicans",
     16.2,
     26
    ],
    [
     "Chicago Bulls",
     16.1,
     26
    ],
    [
     "Golden State Warriors",
     15.9,
     20
    ],
    [
     "Sacramento Kings",
     15.6,
     29
    ]
   ],
   "sql": "SELECT team,\n       opp_fastbreak_points_per_game AS fastbreak_points_per_game,\n       def_rating_rank\nFROM team_defense_snapshot\nORDER BY opp_fastbreak_points_per_game DESC\nLIMIT 5;"
  },
  {
   "id": "chicago-versus-average",
   "question": "How does Chicago's defense compare with the average team?",
   "answer": "Chicago allows 54.8 points in the paint a game; the average defense allows 46.5. Opponents take 31.2% of their shots at the rim against Chicago, compared with 23.2% on average, and make 67.8% of them (average 68.5%).",
   "tags": "bulls chicago compare average league profile rating paint rim three",
   "columns": [
    {
     "key": "team",
     "label": "Team",
     "percent": false
    },
    {
     "key": "def_rating",
     "label": "Def. rating",
     "percent": false
    },
    {
     "key": "pct_of_shots_from_three",
     "label": "Opp. shots from three",
     "percent": true
    },
    {
     "key": "pct_of_shots_at_rim",
     "label": "Opp. shots at rim",
     "percent": true
    },
    {
     "key": "fg_pct_at_rim",
     "label": "Opp. FG% at rim",
     "percent": true
    },
    {
     "key": "paint_points_per_game",
     "label": "Paint points / game",
     "percent": false
    }
   ],
   "rows": [
    [
     "Chicago Bulls",
     117.5,
     38.9,
     31.2,
     67.8,
     54.8
    ],
    [
     "Average of 30 teams",
     114.5,
     42.9,
     23.2,
     68.5,
     46.5
    ]
   ],
   "sql": "SELECT team,\n       def_rating,\n       round(opp_share_of_shots_from_three * 100, 1) AS pct_of_shots_from_three,\n       round(opp_share_of_shots_at_rim * 100, 1) AS pct_of_shots_at_rim,\n       round(opp_fg_pct_at_rim * 100, 1) AS fg_pct_at_rim,\n       opp_paint_points_per_game AS paint_points_per_game\nFROM team_defense_snapshot\nWHERE team = 'Chicago Bulls'\nUNION ALL\nSELECT 'Average of 30 teams',\n       round(avg(def_rating), 1),\n       round(avg(opp_share_of_shots_from_three) * 100, 1),\n       round(avg(opp_share_of_shots_at_rim) * 100, 1),\n       round(avg(opp_fg_pct_at_rim) * 100, 1),\n       round(avg(opp_paint_points_per_game), 1)\nFROM team_defense_snapshot;"
  }
 ]
};
