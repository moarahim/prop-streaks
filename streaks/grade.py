"""Grade a night's page against ESPN box scores and update the ledger (port of reference/grade.py).

A pick wins when the streak breaks: an over streak wins if the result goes under the line, an under
streak wins if it goes over. The exact line is a push; not in ESPN's log for that date is void.
Neither counts. A game that isn't final stays ungraded; grading again later replaces those rows.
Graded against the line on the page, i.e. the last FanDuel line shown before that game started.
"""
import csv
import os

from . import espn, page as P, picks as PK, reversal
from .compute import clean, stat
from .config import LEDGER, MIN_STREAK, PICKS_LEDGER, RULE, RULE_RECORDS, VIEW_MIN_STREAK
from .util import log, pool

OLD_COLS = ['date', 'league', 'game', 'player', 'team', 'market', 'line', 'streak', 'length', 'pick', 'projection', 'rating', 'edge',
            'line_move', 'top_rank', 'alternate', 'filler', 'status', 'result', 'minutes', 'verdict', 'model_correct']
COLS = OLD_COLS + ['fd_over', 'fd_under'] + reversal.COLS


def rec(rows, fmt='of'):
    v = sum(x['verdict'] in ('void', 'push') for x in rows)
    p = sum(x['verdict'] == 'pending' for x in rows)
    extra = (f' · {v} void/push' if v else '') + (f' · {p} not final' if p else '')
    g = [x for x in rows if x['verdict'] in ('hit', 'held')]
    h, n = sum(x['verdict'] == 'hit' for x in g), len(g)
    if fmt == 'wl':
        return f'{h}–{n - h}{extra}' if rows else 'none'
    return f'{h} of {n} · {round(100 * h / n)}%' if n else 'none yet'


def extra(rows):
    v = sum(x['verdict'] in ('void', 'push') for x in rows)
    p = sum(x['verdict'] == 'pending' for x in rows)
    return (f' · {v} void/push' if v else '') + (f' · {p} not final' if p else '')


def moved(x):
    """Is this ledger row a rule pick (config.RULE)? The page highlights the same cards from PAGE.rule
    (MOVED in template.html). A league without a rule or a blank move never qualifies."""
    rule = RULE.get(x['league'])
    need = rule and rule['minMove'].get(x['market'])
    if not need or x['line_move'] in ('', None) or int(x['length'] or 0) < rule['minStreak']:
        return False
    m = float(x['line_move'])
    return (m if x['streak'] == 'O' else -m) >= need


def rule_rec(rows):
    """Record of the rule picks among these ledger rows: (W–L, win %, units), or None if none are decided.
    1 unit each at the ledger's price for the bet side, the side against the streak. Voids, pushes, games
    not final and filler rows don't count."""
    g = [x for x in rows if x['verdict'] in ('hit', 'held') and not int(x.get('filler') or 0) and moved(x)]
    if not g:
        return None
    h = sum(x['verdict'] == 'hit' for x in g)
    u = sum(PK.units(x['fd_under'] if x['streak'] == 'O' else x['fd_over'], x['verdict']) for x in g)
    return f'{h}–{len(g) - h}', f'{round(100 * h / len(g))}%', _units_str(u)


def rule_records(ledger_rows, league):
    """The rule's separate running records (config.RULE_RECORDS): [(label, what it covers, rule_rec), ...].
    Pass every ledger row, not only MIN_STREAK+ ones: the rule includes 3-game streaks."""
    rows = [x for x in ledger_rows if x['league'] == league]
    return [(label, what, rule_rec([x for x in rows if first <= x['date'] <= (last or x['date'])]))
            for label, what, first, last in RULE_RECORDS]


def rule_tile(label, r, what, none='none yet'):
    return [label, f'{r[0]} · {r[1]}' if r else none, (f'{r[2]} · ' if r else '') + what]


PICK_COLS = ['date', 'league', 'game', 'player', 'team', 'market', 'bet', 'line', 'odds', 'streak', 'length', 'late', 'saved_utc',
             'result', 'minutes', 'verdict', 'units']


def _units_str(u):
    return f"{'+' if u > 0 else '−' if u < 0 else ''}{abs(u):.2f}u"


def grade_picks(league, date, page, G, picks_ledger):
    """Grade the saved picks for this night at their saved line and price. Returns (tiles, notes)."""
    saved = PK.load(league, date)
    if not saved:
        return [], []
    by = {f"{g['player']}|{g['market']}": g for g in G}
    rows = []
    for x in saved['picks']:
        g = by.get(x['k'])
        act = '' if g is None else g['result']
        if g is not None and g['verdict'] == 'pending':
            v = 'pending'
        elif act == '':
            v = 'void'
        else:
            a = float(act)
            v = 'push' if a == x['line'] else 'hit' if (a < x['line'] if x['bet'] == 'U' else a > x['line']) else 'held'
        x.update(result=act, verdict=v, units=PK.units(x['odds'], v))
        rows.append(dict(date=page['slate'], league=league, game=x['g'], player=x['player'], team=x['team'], market=x['mkt'],
                         bet='Under' if x['bet'] == 'U' else 'Over', line=x['line'], odds=x['odds'], streak=x['streak'], length=x['length'],
                         late=int(x['late']), saved_utc=saved['saved_utc'], result=act, minutes='' if g is None else g['minutes'],
                         verdict=v, units=x['units']))
    page['picks'], page['picksSaved'] = saved['picks'], saved.get('saved_et', '')
    old = list(csv.DictReader(open(picks_ledger, encoding='utf-8'))) if os.path.exists(picks_ledger) else []
    keep = [x for x in old if not (x['date'] == page['slate'] and x['league'] == league)]
    allr = sorted(keep + rows, key=lambda x: (str(x['date']), x['league'], x['game'], x['player'], x['market']))
    tmp = str(picks_ledger) + '.tmp'
    with open(tmp, 'w', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, fieldnames=PICK_COLS, lineterminator='\n')
        w.writeheader()
        w.writerows(allr)
    os.replace(tmp, picks_ledger)
    hist = [x for x in allr if x['league'] == league]
    u_night = sum(float(x['units']) for x in rows)
    u_all = sum(float(x['units'] or 0) for x in hist)
    nights = len({x['date'] for x in hist})
    tiles = [['Your picks tonight', rec(rows, 'wl'), _units_str(u_night) + ' at the saved prices, 1 unit each'],
             ['Your picks to date', rec(hist), f"{_units_str(u_all)} · {nights} night{'s' if nights != 1 else ''}"]]
    notes = [f"Your {len(rows)} saved pick{'s' if len(rows) != 1 else ''} ({saved.get('saved_et', '')}) are graded at the line and price saved with them."]
    late = [x['player'] for x in rows if x['late']]
    if late:
        notes.append('Saved after tip-off (graded, flagged late): ' + ', '.join(late) + '.')
    log(f"  your picks: {rec(rows, 'wl')}, {_units_str(u_night)}")
    return tiles, notes


def run(league, date, ledger=LEDGER, picks_ledger=PICKS_LEDGER):
    src = P.page_path(league, date)
    page = P.read(src)
    if not page:
        log(f'No page for {league} {date}')
        return None
    sb = {f"{e['away']}@{e['home']}": e for e in espn.scoreboard(league, date)}
    notfinal = sorted({r[0] for r in page['props'] if (sb.get(r[0]) or {}).get('state') != 'post'})
    aids = sorted({v for v in page['ids'].values() if v})
    logs = {}
    for aid, gl in zip(aids, pool(aids, lambda a: espn.gamelog(league, a, date))):
        logs[aid] = 'ERR' if gl is None else next((v['s'] for v in gl.values() if v['d'] == date), None)
    G, voids, short, nolog = [], [], [], []
    rk = lambda x: (str(x['date']), x['league'], x['player'], x['market'])
    old = list(csv.DictReader(open(ledger, encoding='utf-8'))) if os.path.exists(ledger) else []
    was = {rk(x): x for x in old}
    signals = page.setdefault('signals', {})
    for r in page['props']:
        del r[16:]
        aid = page['ids'].get(f'{r[1]}|{r[2]}')
        L = logs.get(aid, 'ERR') if aid else 'ERR'
        act = mins = None
        if L in ('ERR', None) or r[0] in notfinal:
            if r[0] not in notfinal:
                (nolog if L == 'ERR' else voids).append(r[1])
        else:
            act = clean(stat(league, r[4], L))
            if league == 'nba' and L.get('minutes') not in (None, ''):
                try:
                    mins = int(float(L['minutes']))
                except ValueError:
                    mins = None
                if mins is not None and mins < 15:
                    short.append(f'{r[1]} ({mins} min)')
        r += [act, mins]
        side = 'V' if act is None else 'O' if act > r[5] else 'U' if act < r[5] else 'P'
        verdict = 'pending' if r[0] in notfinal else 'void' if side == 'V' else 'push' if side == 'P' else ('held' if side == r[9] else 'hit')
        fd = page.get('fd', {}).get(f'{r[1]}|{r[4]}') or [None, '', '']
        # The reversal signal is the one stored before the game, never worked out again. Pages built before it existed
        # have none: use what the pregame page shows of the streak, else what the ledger already has for this prop.
        k = f'{r[1]}|{r[4]}'
        s = signals.get(k) or reversal.from_row(league, r, page.get('fd', {}).get(k))
        if s:
            signals[k] = s
        G.append(dict(date=page['slate'], league=league, game=r[0], player=r[1], team=r[2], market=r[4], line=r[5], streak=r[9], length=r[10],
                      pick='', projection='', rating='', edge='', line_move='' if r[11] is None else r[11], top_rank='', alternate='', filler='',
                      status=r[14] or '', result='' if act is None else act, minutes='' if mins is None else mins, verdict=verdict,
                      model_correct='', fd_over=fd[1], fd_under=fd[2]))
        prev = was.get(rk(G[-1]), {})
        G[-1].update(reversal.ledger_fields(s) if s else {c: prev.get(c) or '' for c in reversal.COLS})
    # Ledger.
    cur = {rk(x) for x in G}
    rows = sorted([x for x in old if rk(x) not in cur] + G, key=lambda x: (str(x['date']), x['league'], x['game'], x['player'], x['market']))
    tmp = str(ledger) + '.tmp'
    with open(tmp, 'w', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, fieldnames=COLS, lineterminator='\n', extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, ledger)
    pick_tiles, pick_notes = grade_picks(league, date, page, G, picks_ledger)
    # These records count only streaks of MIN_STREAK+ games; shorter ones stay in the file and get their own
    # tiles, which the page shows only while its streak-length switch includes them (4th item: that length).
    allh = [x for x in csv.DictReader(open(ledger, encoding='utf-8')) if x['league'] == league and not int(x.get('filler') or 0)]
    hist = [x for x in allh if int(x['length'] or 0) >= MIN_STREAK]
    G4 = [x for x in G if int(x['length'] or 0) >= MIN_STREAK]
    Gs = [x for x in G if int(x['length'] or 0) < MIN_STREAK]
    nights = len({x['date'] for x in hist})
    new = [x for x in hist if x['date'] >= '20261202']
    tiles = pick_tiles + [
        [f'Every {MIN_STREAK}+ streak, season to date', rec(hist), f"{nights} {league.upper()} night{'s' if nights != 1 else ''} · break-even 52.4%"],
        ['Since the switch to free data (Dec 2)', rec(new), 'FanDuel via SharpAPI'],
        ['5+ game streaks, to date', rec([x for x in hist if int(x['length'] or 0) >= 5]), ''],
        ['Tonight', rec(G4), f'{MIN_STREAK}+ game streaks · a win = the streak broke' + extra(G4)],
    ]
    if league in RULE:
        # From G and allh, not G4 and hist, which are already cut to MIN_STREAK+.
        tonight = [x for x in G if moved(x)]
        tiles.append(rule_tile('Rule picks tonight', rule_rec(tonight), 'the cards marked Rule pick' + extra(tonight), 'none yet' if tonight else 'none'))
        tiles += [rule_tile(f'Rule picks · {label}', r, what) for label, what, r in rule_records(allh, league)]
    for n in range(VIEW_MIN_STREAK, MIN_STREAK):
        gn = [x for x in G if int(x['length'] or 0) == n]
        hn = [x for x in allh if int(x['length'] or 0) == n]
        nn = len({x['date'] for x in hn})
        if gn or hn:
            tiles += [[f'{n}-game streaks tonight', rec(gn), 'a win = the streak broke' + extra(gn), n],
                      [f'{n}-game streaks, to date', rec(hn), f"{nn} {league.upper()} night{'s' if nn != 1 else ''}", n]]
    mo, d = page['slate'][4:6], page['slate'][6:]
    fin = {g: sb[g]['score'].replace('-', '–') for g, _ in page['games'] if g not in notfinal and g in sb}
    notes = ['Graded against the last FanDuel line shown on this page before each game started; FanDuel\'s closing line may differ.',
             'A pick wins when the streak breaks (an over streak goes under, an under streak goes over). Break-even at -110 is 52.4%.']
    if notfinal:
        notes.append('Not final when graded, left ungraded: ' + ', '.join(g.replace('@', ' @ ') for g in notfinal) + '. Grade again once they finish.')
    if voids:
        notes.append('Void (did not play): ' + ', '.join(sorted(set(voids))) + '.')
    if short:
        notes.append('Short minutes, graded as played: ' + ', '.join(sorted(set(short))) + '.')
    if nolog:
        notes.append('No ESPN log, graded as void: ' + ', '.join(sorted(set(nolog))) + '. Grade again later.')
    notes += pick_notes
    page.update(graded=True, gradeDate=f'{mo}/{d}', finals=fin, notes=notes, summary={'tiles': tiles, 'calls': []},
                title=page.get('title', 'Prop streaks').replace(' · graded', '') + ' · graded')
    reversal.attach(page, ledger, tonight=G)
    out = P.page_path(league, date, graded=True)
    P.write(page, out)
    log(f'graded {league} {date}: tonight {rec(G4, "wl")} ({MIN_STREAK}+), {rec(Gs, "wl")} (shorter); season {tiles[len(pick_tiles)][1]}' + (f'; not final: {notfinal}' if notfinal else ''))
    return {'pending': len(notfinal), 'rows': len(G)}
