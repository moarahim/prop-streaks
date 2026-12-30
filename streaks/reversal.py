"""Reversal Signal (NBA only): which props qualify, the fields stored in the ledger, and the running records.

A prop qualifies (settings: config.REVERSAL) when its market is Points, Rebounds or Assists, its streak is
minStreak+ games, today's line has moved at least minMove from the streak's average line in the streak's
direction, and at least one game of the current streak would have won the other side at today's line.
Tier 1 (Strong Reversal) is strongStreak+ games, tier 2 (Reversal) is shorter. The price plays no part.

This is the only place that decides. signal() sees today's line and prices and the streak's own past games,
never tonight's result. slate.build() calls it on every pregame refresh and stores it in PAGE.signals; a game
that has started keeps the line, prices and signal it had (see slate.py). grade.py copies the stored signal to
the ledger, and the page only draws it.
"""
import csv

from . import compute, espn, page as P
from .config import LEDGER, MARKETS, REVERSAL, lines_file
from .lines import Lines
from .util import log, norm, pool

# Ledger columns. reversal_sample keeps the two records apart: 'live' = the signal was on the page before the
# game started, 'backtest' = worked out afterwards from stored pregame data. Blank = NFL, or not enough data.
COLS = ['reversal_qualified', 'reversal_tier', 'streak_average_line', 'directional_line_move', 'flipped_games_count',
        'flipped_games_percentage', 'recommended_side', 'recommended_price', 'reversal_sample']
NAMES = {1: 'Strong Reversal', 2: 'Reversal'}
# Older ledger rows use SportsLine's team abbreviations.
ABBR = {'UTA': 'UTAH', 'WAS': 'WSH', 'PHO': 'PHX'}


def signal(league, market, line, side, length, games, over='', under='', live=False):
    """The signal for one prop, or None when the league has none or the streak's games aren't all known.

    side, length: the current streak ('O'/'U', games). games: that streak's games only, newest first, as
    (that game's line, result). over, under: today's prices as recorded ('' = none).
    Returns q (qualifies, 1/0), t (tier, 0 if it doesn't), n (games), avg (streak's average line), mv (line move,
    positive toward the streak), fl (the games that would have won the other side at today's line, as games ago:
    0 = the last one), side (the other side) and price (its price, '' if not recorded); live when live."""
    cfg = REVERSAL.get(league)
    if not cfg or line is None or not length or len(games) != length:
        return None
    if any(ln is None or res is None or not (res > ln if side == 'O' else res < ln) for ln, res in games):
        return None
    up = 1 if side == 'O' else -1
    # Compared as totals, so the average is never rounded (lines are halves, which floats hold exactly).
    total = up * (line * length - sum(ln for ln, _ in games))
    # Strictly past today's line: a result equal to it would have been a push.
    fl = [i for i, (_, res) in enumerate(games) if (res < line if side == 'O' else res > line)]
    q = market in cfg['markets'] and length >= cfg['minStreak'] and total >= cfg['minMove'] * length and bool(fl)
    s = {'q': int(q), 't': (1 if length >= cfg['strongStreak'] else 2) if q else 0, 'n': length,
         'avg': round(sum(ln for ln, _ in games) / length, 4), 'mv': round(total / length, 4), 'fl': fl,
         'side': 'U' if side == 'O' else 'O', 'price': (under if side == 'O' else over) or ''}
    if live:
        s['live'] = 1
    return s


def from_row(league, r, fd):
    """signal() from a stored page row, for pages built before the signal existed. The chart holds the streak's
    games (oldest first) as they were before the game; None if the streak is longer than the chart."""
    games = [(x[2], x[3]) for x in reversed(r[13][-r[10]:])]
    return signal(league, r[4], r[5], r[9], r[10], games, *(fd or [None, '', ''])[1:3])


def ledger_fields(s):
    """COLS for one ledger row from signal()'s result (None = all blank)."""
    if s is None:
        return dict.fromkeys(COLS, '')
    return dict(zip(COLS, (s['q'], s['t'] or '', s['avg'], s['mv'], len(s['fl']), round(100 * len(s['fl']) / s['n'], 1),
                           'Under' if s['side'] == 'U' else 'Over', s['price'], 'live' if s.get('live') else 'backtest')))


# ---- Records

def _profit(price, verdict):
    """Units won or lost risking 1 unit at the recorded price; None without one. Never an assumed price."""
    try:
        o = float(price)
    except (TypeError, ValueError):
        return None
    if verdict == 'held':
        return -1.0
    return (o / 100 if o > 0 else 100 / -o) if verdict == 'hit' else 0.0


def record(rows):
    """Record of these ledger rows' reversal picks. w, l, void (did not play) and push; hit (win %), units and
    roi at the recorded prices. Picks with no recorded price have no units, so they are kept apart, in noprice."""
    def count(g):
        c = {k: sum(x['verdict'] == v for x in g) for k, v in (('w', 'hit'), ('l', 'held'), ('void', 'void'), ('push', 'push'))}
        n, days = c['w'] + c['l'], sorted(x['date'] for x in g)
        return {**c, 'n': n, 'hit': 100 * c['w'] / n if n else None, 'from': days[0] if days else '', 'to': days[-1] if days else ''}
    g = [x for x in rows if str(x.get('reversal_qualified')) == '1' and x['verdict'] != 'pending' and not int(x.get('filler') or 0)]
    priced = [x for x in g if _profit(x['recommended_price'], x['verdict']) is not None]
    out = count(priced)
    out['units'] = sum(_profit(x['recommended_price'], x['verdict']) for x in priced)
    out['roi'] = 100 * out['units'] / out['n'] if out['n'] else None
    out['noprice'] = count([x for x in g if _profit(x['recommended_price'], x['verdict']) is None])
    return out


def records(rows, league):
    """{'backtest' | 'live': {1 | 2 | 'all': record}}. Backtest and live are never added together."""
    rows = [x for x in rows if x['league'] == league]
    return {s: {t: record([x for x in rows if x.get('reversal_sample') == s and (t == 'all' or str(x.get('reversal_tier')) == str(t))])
                for t in (1, 2, 'all')} for s in ('backtest', 'live')}


def num(v, digits, unit=''):
    return f"{'+' if v > 0 else '−' if v < 0 else ''}{abs(v):.{digits}f}{unit}"


def wl(r):
    return f"{r['w']}–{r['l']}"


def span(r):
    """'Dec 2–29' or 'Oct 27–Dec 1' for a record's first and last night."""
    mon = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()
    (a, x), (b, y) = [(mon[int(d[4:6]) - 1], int(d[6:])) for d in (r['from'], r['to'])]
    return f'{a} {x}' if (a, x) == (b, y) else f'{a} {x}–{y}' if a == b else f'{a} {x}–{b} {y}'


def attach(pg, ledger=LEDGER, tonight=None):
    """Put the dashboard's records on a page (PAGE.reversal), from the ledger as it is now. tonight: this night's
    graded ledger rows. A league without the signal gets nothing, and the page then shows none of it."""
    cfg = REVERSAL.get(pg['league'])
    if not cfg:
        return pg
    rs = records(csv.DictReader(open(ledger, encoding='utf-8')) if ledger.exists() else [], pg['league'])
    tiles = []
    for t, label in ((1, 'Historical Strong Reversals'), ('all', 'Historical, all Reversals')):
        b, lv = rs['backtest'][t], rs['live'][t]
        np = b['noprice']
        tiles.append([label, f"{wl(b)} · ROI\u00a0{num(b['roi'], 1, '%')}" if b['n'] else 'none yet',
                      [f"Backtest, {span(b)}: {b['hit']:.0f}% won, {num(b['units'], 2, 'u')}" if b['n'] else 'Backtest: no priced picks yet']
                      + ([f"{span(np)}: {wl(np)}, no prices stored"] if np['n'] else [])
                      + [f"Live, {span(lv)}: {wl(lv)}, {num(lv['units'], 2, 'u')}, ROI {num(lv['roi'], 1, '%')}" if lv['n'] else 'Live: none graded yet']])
    pg['reversal'] = {'strong': cfg['strongStreak'], 'min': cfg['minStreak'], 'minMove': cfg['minMove'], 'markets': cfg['markets'], 'history': tiles}
    if tonight is not None:
        def line(r):
            return (wl(r) + f", {num(r['units'], 2, 'u')}" if r['n'] else 'none decided') + (f", {r['void'] + r['push']} void/push" if r['void'] + r['push'] else '')
        pg['reversal']['tonight'] = {t: line(record([x for x in tonight if str(x['reversal_tier']) == str(t)])) for t in (1, 2)}
    return pg


# ---- Backfill

def _history(league, rows):
    """{ledger key: signal} for rows with no usable page, from data/lines and ESPN's game logs. Only when that
    reproduces the ledger's streak exactly (same side and length); a streak that doesn't come out the same is left out."""
    out, todo = {}, []
    teams, stores = espn.team_by_abbr(league), {}
    for x in rows:
        d = _iso(x['date'])
        f = lines_file(league, d)
        if f not in stores:
            L = Lines(f)
            stores[f] = L, {(r['game_date_et'], norm(r['player']), r['market']): r['espn_athlete_id'] for r in L.rows.values()}
        aid = stores[f][1].get((d, norm(x['player']), x['market']))
        team = teams.get(ABBR.get(x['team'], x['team']))
        if aid and team and x['market'] in MARKETS[league]:
            todo.append((x, d, aid, team['id'], stores[f][0]))
    if not todo:
        return out
    last = max(d for _, d, *_ in todo)
    aids, tids = sorted({t[2] for t in todo}), sorted({t[3] for t in todo})
    logs = dict(zip(aids, pool(aids, lambda a: espn.gamelog(league, a, last))))
    scheds = dict(zip(tids, pool(tids, lambda t: espn.schedule(league, t, last))))
    for x, d, aid, tid, L in todo:
        seq = compute.sequence(league, d, aid, x['market'], scheds[tid], logs[aid], L)   # only games before d
        if compute.streak(seq) == (x['streak'], int(x['length'])):
            out[_key(x)] = signal(league, x['market'], float(x['line']), x['streak'], int(x['length']),
                                  [(q['line'], q['res']) for q in seq[:int(x['length'])]], x['fd_over'], x['fd_under'])
    return out


def _iso(d):
    return f'{d[:4]}-{d[4:6]}-{d[6:]}'


def _key(x):
    return x['date'], x['league'], x['player'], x['market']


def backfill(ledger=LEDGER):
    """Fill COLS on ledger rows that have none. Uses the night's pregame page where there is one (its line, prices
    and the streak's games as they stood), else _history(). Never touches a row that has a signal, or any other column."""
    with open(ledger, encoding='utf-8', newline='') as fh:
        rd = csv.DictReader(fh)
        rows, cols = list(rd), list(rd.fieldnames)
    todo = [x for x in rows if x['league'] in REVERSAL and not x.get('reversal_sample')]
    pages, found, rest = {}, {}, []
    for x in todo:
        k = x['league'], _iso(x['date'])
        if k not in pages:
            pg = P.read(P.page_path(*k)) or {'props': []}
            pages[k] = {(r[1], r[4]): r for r in pg['props']}
        r = pages[k].get((x['player'], x['market']))
        s = None
        if r and (r[5], r[9], r[10]) == (float(x['line']), x['streak'], int(x['length'])):
            s = from_row(x['league'], r, [r[5], x['fd_over'], x['fd_under']])
        if s:
            found[_key(x)] = s
        else:
            rest.append(x)
    n = len(found)
    for lg in REVERSAL:
        found.update(_history(lg, [x for x in rest if x['league'] == lg]))
    for x in rows:
        if _key(x) in found:
            x.update(ledger_fields(found[_key(x)]))
    tmp = ledger.with_suffix('.tmp')
    with open(tmp, 'w', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, fieldnames=cols + [c for c in COLS if c not in cols], lineterminator='\n', restval='')
        w.writeheader()
        w.writerows(rows)
    tmp.replace(ledger)
    log(f'reversal backfill: {len(todo)} rows without a signal, {n} filled from their pregame page, {len(found) - n} from stored lines and ESPN, '
        f'{len(todo) - len(found)} left blank (streak not reproducible from the data on file)')
