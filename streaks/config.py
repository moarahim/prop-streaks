"""League settings, market maps and paths. Edit MARKETS / SHARP_MARKETS to add or drop markets."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'data'
LINES_DIR = DATA / 'lines'
PICKS_DIR = DATA / 'picks'
DOCS = ROOT / 'docs'
LEDGER = DATA / 'prop-streaks-ledger.csv'
PICKS_LEDGER = DATA / 'picks-ledger.csv'
TEMPLATE = ROOT / 'streaks' / 'template.html'
# GitHub repo that receives "Picks ..." issues from the page's Save button.
REPO = os.environ.get('GITHUB_REPOSITORY') or 'moarahim/prop-streaks'

MIN_STREAK = 4          # raised from 3 on Dec 3, 2026: 3-game streaks broke 51.1% (NBA), below break-even
# Shortest streak put on the page at all (Dec 19, 2026). The page's streak-length switch picks what shows
# (2+ to 7+, opens on 3+). Every streak is graded into the ledger, but the "every streak" records stay MIN_STREAK+.
VIEW_MIN_STREAK = 2
# The highlighted "rule picks" (Dec 30, 2026), by league; a league not listed here has no rule. A card is one when
# its market is in minMove, its streak is minStreak+ games, and tonight's line minus the streak's average line
# (line_move) is at least minMove toward the streak: up on an over streak, down on an under streak. The bet is
# still the other side. This is the only copy: moved() in grade.py reads it here, and page.render() puts it in
# PAGE.rule for MOVED in template.html.
RULE = {
    'nba': {'minStreak': 3, 'minMove': {'Points': 2, 'Rebounds': 1, 'Assists': 1}},
}
# The rule's running records: label, what it covers, first and last ledger date (None = still running).
# Never add them together: the rule was found on the second one's games.
RULE_RECORDS = [
    ('Since Dec 30', 'live', '20261230', None),
    ('Dec 2–29', 'the games used to find the rule', '20261202', '20261229'),
]
# Reversal Signal (Dec 30, 2026), by league; a league not listed here has none. Read only by streaks/reversal.py.
REVERSAL = {
    'nba': {'markets': ['Points', 'Rebounds', 'Assists'], 'minStreak': 3, 'strongStreak': 4, 'minMove': 1.0},
}
CHART_GAMES = 7          # games shown on each chart (more if the streak is longer, max 10)
CHART_MAX = 10

# Market name on the page -> ESPN game-log stat keys (summed for combos).
MARKETS = {
    'nba': {
        'Points': ['points'],
        'Rebounds': ['totalRebounds'],
        'Assists': ['assists'],
        'PTS + REB': ['points', 'totalRebounds'],
        'PTS + AST': ['points', 'assists'],
        'REB + AST': ['totalRebounds', 'assists'],
        'PTS + AST + REB': ['points', 'assists', 'totalRebounds'],
        # Owner chose the core 7 only (Dec 2, 2026). To add later, uncomment here and in SHARP_MARKETS:
        # 'Steals': ['steals'], 'Blocks': ['blocks'],
    },
    'nfl': {
        'Receiving Yards': ['receivingYards'],
        'Receptions': ['receptions'],
        'Rushing Yards': ['rushingYards'],
        'Passing Yards': ['passingYards'],
        'Pass TDs': ['passingTouchdowns'],
        'Rush + Rec Yards': ['rushingYards', 'receivingYards'],
        # Not in SharpAPI's feed (dropped Dec 2, 2026): Carries ['rushingAttempts'],
        # Pass Completions ['completions'], Pass Attempts ['passingAttempts'], Interceptions ['interceptions'].
    },
}

# SharpAPI market_type -> page market name.
SHARP_MARKETS = {
    'nba': {
        'player_points': 'Points',
        'player_rebounds': 'Rebounds',
        'player_assists': 'Assists',
        'player_points_+_rebounds': 'PTS + REB',
        'player_points_+_assists': 'PTS + AST',
        'player_rebounds_+_assists': 'REB + AST',
        'player_points_+_rebounds_+_assists': 'PTS + AST + REB',
        # 'player_steals': 'Steals', 'player_blocks': 'Blocks',
    },
    'nfl': {
        'player_receiving_yards': 'Receiving Yards',
        'player_receptions': 'Receptions',
        'player_rushing_yards': 'Rushing Yards',
        'player_passing_yards': 'Passing Yards',
        'player_passing_touchdowns': 'Pass TDs',
        'player_rushing_+_receiving_yards': 'Rush + Rec Yards',
    },
}

SPORT = {'nba': 'basketball', 'nfl': 'football'}

# Box-score keys fetched when grading (minutes is NBA-only).
GRADE_KEYS = {
    'nba': ['minutes', 'points', 'totalRebounds', 'assists', 'steals', 'blocks'],
    'nfl': ['passingYards', 'passingTouchdowns', 'rushingYards', 'receptions', 'receivingYards'],
}


def season(league, date):
    """ESPN season number and label for an ET date 'YYYY-MM-DD'."""
    y, m = int(date[:4]), int(date[5:7])
    if league == 'nba':
        s = y + 1 if m >= 8 else y
        return s, f'{s - 1}-{str(s)[2:]}'
    s = y if m >= 3 else y - 1
    return s, str(s)


def lines_file(league, date):
    return LINES_DIR / f'{league}-{season(league, date)[1]}.csv'
