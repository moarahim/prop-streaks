# Prop streaks (free data)

Builds the nightly NBA and NFL player-prop streak pages with no SportsLine:

- **Tonight's lines and prices**: FanDuel, via SharpAPI's free tier (60 s delay, 12 requests a minute).
- **Results, rosters, schedules, injuries**: ESPN's public JSON.
- **Past lines**: `data/lines/*.csv`, seeded from SportsLine's FanDuel history through Dec 1, 2026, then extended every night with the last pregame line seen on SharpAPI.

Every verified streak of 3+ games is listed, sorted by streak length within each game, games in tip-off order. The bet is always the other side of the streak (over streak = bet the Under).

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

## Grading rules
A pick wins when the streak breaks. The exact line is a push; not in ESPN's log is void; neither counts. Games not final stay ungraded and are graded again on the next run. NBA players under 15 minutes are graded as played and listed in the notes. Graded against the last FanDuel line shown on the page before each game started.
