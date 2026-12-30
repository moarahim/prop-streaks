# Prop streaks (free data)

Builds the nightly NBA and NFL player-prop streak pages with no SportsLine:

- **Tonight's lines and prices**: FanDuel, via SharpAPI's free tier (60 s delay, 12 requests a minute).
- **Results, rosters, schedules, injuries**: ESPN's public JSON.
- **Past lines**: `data/lines/*.csv`, seeded from SportsLine's FanDuel history through Dec 1, 2026, then extended every night with the last pregame line seen on SharpAPI.

Every verified streak of 2+ games is listed (since Dec 19, 2026; only 4+ before that), sorted by streak length within each game, games in tip-off order. The bet is always the other side of the streak (over streak = bet the Under).

The **streak-length switch** at the left of the filters shows 2+, 3+, 4+, 5+, 6+ or 7+ games, each with its number of cards; lengths with no cards are left out. It sets the cards, each game's header count, the "x of y props" count and the subtitle. Pages open on 3+, then on whatever that browser last chose; if that length has no cards tonight, on 3+, or else 2+.

Every streak is graded into the ledger, but the "every streak" records (the index, the season tiles, 5+) count only 4+ streaks (`MIN_STREAK` in `streaks/config.py`; 3-game streaks were dropped from them on Dec 3, 2026, when they had broken only 51.1% of the time in the NBA, below the 52.4% break-even). Graded pages show the 2-game tiles at 2+ and the 3-game tiles at 2+ and 3+. The shortest streak on the page is `VIEW_MIN_STREAK`.

## Reversal Signal (NBA only, since Dec 30, 2026)
A prop qualifies when all of these are true (`REVERSAL` in `streaks/config.py`; the price plays no part):
- The market is Points, Rebounds or Assists.
- The streak is 3+ games.
- Tonight's line has moved at least 1.0 from the streak's average line (unrounded), in the streak's direction.
- At least one game of the current streak would have won the other side at tonight's line. A result equal to tonight's line is a push and doesn't count.

The bet is the other side of the streak. **Strong Reversal** (tier 1, green) is 4+ games, **Reversal** (tier 2, blue) is exactly 3. The card shows the numbers behind it, and the chart rings the results that would have won. The dashboard at the top counts tonight's signals (tap a count to filter) and shows the records; the filter group has All signals, Strong Reversals, All Reversals and No Reversals. Asking for reversals lowers the streak-length switch if it would hide some, and leaving the filter puts it back.

**Where it is decided**: only in `streaks/reversal.py`. Every pregame build or refresh works it out again and stores it on the page (`PAGE.signals`). Once ESPN lists a game as started, its line, prices and signal stay as they were. Grading copies the stored signal to the ledger and never works it out from results.

**Ledger columns** (every NBA prop, blank for NFL): `reversal_qualified`, `reversal_tier`, `streak_average_line`, `directional_line_move` (+ = toward the streak), `flipped_games_count`, `flipped_games_percentage`, `recommended_side`, `recommended_price`, and `reversal_sample`, which keeps two records apart:
- `live`: the signal was on the page before the game started.
- `backtest`: worked out afterwards from stored pregame data by `python -m streaks backfill-signals`, which only fills rows that have no signal. A row stays blank when its streak can't be reproduced from the data on file.

**Records** risk 1 unit per pick at the recorded price. A pick with no recorded price has no units or ROI and is counted on a line of its own (every game before Dec 2, 2026); a price is never assumed. The figures come from the ledger each time a page is built.

## Rule picks (NBA only, since Dec 30, 2026)
The cards marked "Rule pick", with a purple bar unless the card is also a Reversal Signal, whose colors come first. A card is a rule pick when all three are true:
- The market is Points, Rebounds or Assists (no combos).
- The streak is 3+ games.
- The line has moved toward the streak: tonight's line minus the streak's average line is at least 2 for Points, or 1 for Rebounds and Assists (up on an over streak, down on an under streak).

The bet is still the other side of the streak. The highlight doesn't hide or reorder anything, and NFL pages have none. It replaced the old highlight (4+ games, any market, line move of 1+).

The rule is defined once, as `RULE` in `streaks/config.py`. `moved()` in `streaks/grade.py` reads it there, and `page.render()` puts it in `PAGE.rule` for the template every time a page is written, so grading or saving picks from a page built before the rule existed still highlights the right cards.

**Running record**: wins, losses, win % and units at 1 unit each, at the ledger's FanDuel price for the bet side (`fd_under` on an over streak, `fd_over` on an under streak). Voids, pushes and filler rows don't count. There are two records, on the index and on graded NBA pages, and they are never added together (`RULE_RECORDS` in `streaks/config.py`):
- **Since Dec 30**: live.
- **Dec 2–29**: the games used to find the rule, 68–36, +17.0 units. The rule was picked because it fit these games, so this isn't a fair test of it.

Graded NBA pages also have a **Rule picks tonight** tile. Pages graded before Dec 30, 2026 keep the old highlight and tiles.

## Markets
- NBA: Points, Rebounds, Assists, PTS + REB, PTS + AST, REB + AST, PTS + AST + REB.
- NFL: Receiving Yards, Receptions, Rushing Yards, Passing Yards, Pass TDs, Rush + Rec Yards.
  SharpAPI has no Carries, Pass Completions, Pass Attempts or Interceptions. Rush + Rec Yards has no backfill, so its streaks start appearing after three captured weeks.

To add a market, add it to `MARKETS` and `SHARP_MARKETS` in `streaks/config.py`.

## Commands (Python 3.12, standard library only)
```
python -m streaks build            # today's slate: props, streaks, page, capture lines
python -m streaks refresh          # same, only within ~2h of the first game until the last tip
python -m streaks grade            # grade the last 3 nights that need it, update the ledger
python -m streaks rebuild --league nba --date 2026-11-30   # past night from stored lines (check)
python -m streaks gaps             # finished games with no stored lines
python -m streaks backfill-signals # reversal columns for ledger rows that have none
```
Locally the SharpAPI key is read from `../sharpapi_key.txt` (or `SHARPAPI_KEY` / `SHARPAPI_KEY_FILE`). It is only sent in the `X-API-Key` header and never logged or written.

Tests: `python -m unittest discover tests` (signal rules, freezing at the start, grading, and the Dec 2–29, 2026 record).
Page checks, after `npm install`: `node tools/check.js docs/<page>.html` (renders, no sideways scroll) and `node tools/test-reversals.js docs/<page>.html` (signal cards, filters, dashboard).

## Schedule (GitHub Actions, `.github/workflows/streaks.yml`)
| Job | UTC | Eastern (winter) |
|---|---|---|
| grade | 14:00 | 9:00 AM |
| build | 16:00 | 11:00 AM |
| refresh | :15 and :45, 15:15–04:45 | 10:15 AM–11:45 PM (skips outside the pregame window) |

Each run commits `data/` and `docs/` and deploys `docs/` to GitHub Pages. One run at a time.

## Files
- `data/lines/nba-2026-27.csv`, `data/lines/nfl-2026.csv`: one row per game, player, market (ESPN event and athlete ids).
- `data/prop-streaks-ledger.csv`: graded picks (old columns kept; SportsLine-only columns blank from Dec 2; `fd_over`, `fd_under` and the reversal columns added).
- `docs/`: the published pages and `index.html`.

## Running it from the page
GitHub's scheduler hasn't started any scheduled runs for this repo so far (Dec 2–3, 2026), so runs can also be started from the pages:
- **Update lines now** (each night's page) and **Update today's pages** (index) open a prefilled `Run build` issue; **Grade last night** (index) opens `Run grade`. Tap **Submit new issue**; the run replies on the issue and closes it, usually in 2 to 3 minutes.
- Only issues opened by the repo owner run anything; anyone else's issue is skipped by the workflow and uses nothing.
- Even the owner is limited to **24 manual runs a day, at least 10 minutes apart** (`streaks/gate.py`, log in `data/manual-runs.json`), which keeps SharpAPI well under its limits (a build is about 13 requests).
- A build always saves the current pregame lines, so updating once shortly before tip-off keeps the line history close to closing lines.

## On each card
- **Season avg**: the player's average for that prop over every regular-season game he played before tonight (any team), with the game count.
- **Last vs**: the player's last game this season against tonight's opponent (with any team, games he missed skipped): the result, that game's FanDuel line and whether it went Over or Under. "No line on file" when that game has no stored line; "none this season" when they haven't met. Only this season, since stored lines start with it.
- **Earlier streaks**: this season's streaks of 2+ games before the current one, newest first (O5 = five straight Overs), each game against its own FanDuel line with the same rules as the streak itself: a missed game, a push or a game with no stored line ends one. The streak's own side is in bold, with the longest earlier one on that side; "none" if there wasn't one. (This replaced "Vs tonight's line" on Dec 19, 2026, which counted the current streak against tonight's line.)

## Favorites and saved picks
- Tap ☆ on any card to add it to **Favorites**. The panel at the top lists them side by side (bet and price, streak with the longest earlier one on its side, line move, how often the bet side beat tonight's line in the charted games, average of the last 5, season average, last game vs tonight's opponent, injury status). **★ Favorites** in the filters shows only those cards, whatever their streak length; clicking a name in the panel jumps to its card, lowering the streak-length switch if needed. Favorites are kept in that browser (per league and night).
- Tick **Final** on the ones you're betting and press **Save final picks**. That opens a prefilled GitHub issue (`Picks NBA YYYY-MM-DD`); tap **Submit new issue**. The `save picks` workflow (`.github/workflows/picks.yml`) stores them in `data/picks/`, marks them on the page, comments and closes the issue. Saving again replaces that night's picks.
- Only issues opened by the repo owner are processed. The issue text is parsed as JSON and every pick must match a prop on that night's page with the bet against the streak.
- The next morning's grade scores them at the **line and price saved with them** (1 unit each, −110 if no price), writes `data/picks-ledger.csv`, and shows the record and units on the graded page and the index. Picks saved after their game started are graded but flagged late.
- The repo is public, so saved picks (issues and `data/picks`) are public too.

## Grading rules
A pick wins when the streak breaks. The exact line is a push; not in ESPN's log is void; neither counts. Games not final stay ungraded and are graded again on the next run. NBA players under 15 minutes are graded as played and listed in the notes. Graded against the last FanDuel line shown on the page before each game started.
