# Prop streaks (free data)

Builds the nightly NBA and NFL player-prop streak pages with no SportsLine:

- **Tonight's lines and prices**: FanDuel, via SharpAPI's free tier (60 s delay, 12 requests a minute).
- **Results, rosters, schedules, injuries**: ESPN's public JSON.
- **Past lines**: `data/lines/*.csv`, seeded from SportsLine's FanDuel history through Dec 1, 2026, then extended every night with the last pregame line seen on SharpAPI.

Every verified streak of 4+ games is listed (3-game streaks were dropped on Dec 3, 2026: they broke only 51.1% of the time in the NBA, below the 52.4% break-even), sorted by streak length within each game, games in tip-off order. The bet is always the other side of the streak (over streak = bet the Under).

Since Dec 19, 2026 each page also carries every 2- and 3-game streak. They show only in the **2+ streaks** view (the switch at the left of the filters; the page opens in the 4+ view unless that browser last chose 2+). They are graded into the ledger like the rest, and graded pages show their own 2-game and 3-game tiles in that view, but every record (the index, the season tiles, line move, 5+) still counts only 4+ streaks. The shortest streak on the page is `VIEW_MIN_STREAK` in `streaks/config.py`.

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
```
Locally the SharpAPI key is read from `../sharpapi_key.txt` (or `SHARPAPI_KEY` / `SHARPAPI_KEY_FILE`). It is only sent in the `X-API-Key` header and never logged or written.

Render check: `npm install` then `node tools/check.js docs/<page>.html`.

## Schedule (GitHub Actions, `.github/workflows/streaks.yml`)
| Job | UTC | Eastern (winter) |
|---|---|---|
| grade | 14:00 | 9:00 AM |
| build | 16:00 | 11:00 AM |
| refresh | :15 and :45, 15:15–04:45 | 10:15 AM–11:45 PM (skips outside the pregame window) |

Each run commits `data/` and `docs/` and deploys `docs/` to GitHub Pages. One run at a time.

## Files
- `data/lines/nba-2026-27.csv`, `data/lines/nfl-2026.csv`: one row per game, player, market (ESPN event and athlete ids).
- `data/prop-streaks-ledger.csv`: graded picks (old columns kept; SportsLine-only columns blank from Dec 2; `fd_over`, `fd_under` added).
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
- Tap ☆ on any card to add it to **Favorites**. The panel at the top lists them side by side (bet and price, streak with the longest earlier one on its side, line move, how often the bet side beat tonight's line in the charted games, average of the last 5, season average, last game vs tonight's opponent, injury status). **★ Favorites** in the filters shows only those cards, in either view. Favorites are kept in that browser (per league and night).
- Tick **Final** on the ones you're betting and press **Save final picks**. That opens a prefilled GitHub issue (`Picks NBA YYYY-MM-DD`); tap **Submit new issue**. The `save picks` workflow (`.github/workflows/picks.yml`) stores them in `data/picks/`, marks them on the page, comments and closes the issue. Saving again replaces that night's picks.
- Only issues opened by the repo owner are processed. The issue text is parsed as JSON and every pick must match a prop on that night's page with the bet against the streak.
- The next morning's grade scores them at the **line and price saved with them** (1 unit each, −110 if no price), writes `data/picks-ledger.csv`, and shows the record and units on the graded page and the index. Picks saved after their game started are graded but flagged late.
- The repo is public, so saved picks (issues and `data/picks`) are public too.

## Grading rules
A pick wins when the streak breaks. The exact line is a push; not in ESPN's log is void; neither counts. Games not final stay ungraded and are graded again on the next run. NBA players under 15 minutes are graded as played and listed in the notes. Graded against the last FanDuel line shown on the page before each game started.
