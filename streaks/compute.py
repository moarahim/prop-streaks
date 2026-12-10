"""Streak rules, ported from the old pipeline (reference/sportsline-pipeline-scriptA.js).

Walk the player's team's completed regular-season games before the slate date, newest first:
  - player not in ESPN's game log for that game -> MISS, ends the streak
  - played but no stored line for that game      -> GAP, ends the streak
  - else compare ESPN's result with that game's own line: O, U or P; a push ends the streak.
NFL byes are not games, so they never break a streak. Combos are sums of ESPN box-score stats.
"""
from .config import CHART_GAMES, CHART_MAX, MARKETS


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def clean(v):
    return None if v is None else int(v) if float(v).is_integer() else round(v, 2)


def stat(league, mkt, stats):
    return sum(num(stats.get(k)) for k in MARKETS[league][mkt])


def sequence(league, date, aid, mkt, games, gl, lines):
    """games: team schedule newest first; gl: athlete game log; lines: Lines store."""
    gl = gl or {}
    by_date = {v['d']: v for v in gl.values() if v.get('d')}
    seq = []
    for g in games:
        if g['d'] >= date:
            continue
        lg = gl.get(g['id']) or by_date.get(g['d'])
        line = lines.line(aid, mkt, g['d'])
        res = clean(stat(league, mkt, lg['s'])) if lg else None
        st = 'MISS' if lg is None else 'GAP' if line is None else 'O' if res > line else 'U' if res < line else 'P'
        seq.append({'d': g['d'], 'opp': g['opp'], 'home': g['home'], 'neutral': g['neutral'], 'line': line, 'res': res, 'st': st})
    return seq


def streak(seq):
    d, n = None, 0
    for q in seq:
        if q['st'] not in ('O', 'U'):
            break
        if d is None:
            d = q['st']
        if q['st'] != d:
            break
        n += 1
    return d, n


def line_move(line, seq, n):
    if not n:
        return None
    avg = sum(q['line'] for q in seq[:n]) / n
    return round(line - avg, 2)


def chart(seq, n):
    w = min(len(seq), CHART_MAX, max(CHART_GAMES, n + 1))
    out = []
    for q in reversed(seq[:w]):
        a = [q['d'][5:].replace('-', '/'), q['opp'] if q['neutral'] or q['home'] else '@' + q['opp'], q['line'], q['res']]
        if q['neutral']:
            a.append(1)
        out.append(a)
    return out


def season_avg(league, mkt, gl, date):
    """(average, games) of the market's stat over every regular-season game the player played before
    `date`, any team. ESPN's game log lists only games played."""
    v = [stat(league, mkt, x['s']) for x in (gl or {}).values() if x.get('d') and x['d'] < date]
    return (round(sum(v) / len(v), 2), len(v)) if v else (None, 0)


def vs_line(seq, line, d):
    """Straight games, newest first, whose result landed on side d ('O'/'U') of tonight's line.
    Stored lines don't matter here; a missed game or a result equal to the line ends it, like the streak."""
    n = 0
    for q in seq:
        if q['res'] is None or not (q['res'] > line if d == 'O' else q['res'] < line):
            break
        n += 1
    return n
