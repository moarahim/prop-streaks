"""Grade a night's page against ESPN box scores and update the ledger (port of reference/grade.py).

A pick wins when the streak breaks: an over streak wins if the result goes under the line, an under
streak wins if it goes over. The exact line is a push; not in ESPN's log for that date is void.
Neither counts. A game that isn't final stays ungraded; grading again later replaces those rows.
Graded against the line on the page, i.e. the last FanDuel line shown before that game started.
"""
import csv
import os

from . import espn, page as P
from .compute import clean, stat
from .config import LEDGER
from .util import log, pool

OLD_COLS = ['date', 'league', 'game', 'player', 'team', 'market', 'line', 'streak', 'length', 'pick', 'projection', 'rating', 'edge',
            'line_move', 'top_rank', 'alternate', 'filler', 'status', 'result', 'minutes', 'verdict', 'model_correct']
COLS = OLD_COLS + ['fd_over', 'fd_under']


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
    if x['line_move'] in ('', None):
        return False
    m = float(x['line_move'])
    return (x['streak'] == 'O' and m >= 1) or (x['streak'] == 'U' and m <= -1)


def run(league, date, ledger=LEDGER):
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
        G.append(dict(date=page['slate'], league=league, game=r[0], player=r[1], team=r[2], market=r[4], line=r[5], streak=r[9], length=r[10],
                      pick='', projection='', rating='', edge='', line_move='' if r[11] is None else r[11], top_rank='', alternate='', filler='',
                      status=r[14] or '', result='' if act is None else act, minutes='' if mins is None else mins, verdict=verdict,
                      model_correct='', fd_over=fd[1], fd_under=fd[2]))
    # Ledger.
    rk = lambda x: (str(x['date']), x['league'], x['player'], x['market'])
    cur = {rk(x) for x in G}
    old = list(csv.DictReader(open(ledger, encoding='utf-8'))) if os.path.exists(ledger) else []
    rows = sorted([x for x in old if rk(x) not in cur] + G, key=lambda x: (str(x['date']), x['league'], x['game'], x['player'], x['market']))
    tmp = str(ledger) + '.tmp'
    with open(tmp, 'w', newline='', encoding='utf-8') as fh:
        w = csv.DictWriter(fh, fieldnames=COLS, lineterminator='\n', extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, ledger)
    hist = [x for x in csv.DictReader(open(ledger, encoding='utf-8')) if x['league'] == league and not int(x.get('filler') or 0)]
    nights = len({x['date'] for x in hist})
    new = [x for x in hist if x['date'] >= '20261202']
    tiles = [
        ['Every 3+ streak, season to date', rec(hist), f"{nights} {league.upper()} night{'s' if nights != 1 else ''} · break-even 52.4%"],
        ['Since the switch to free data (Dec 2)', rec(new), 'FanDuel via SharpAPI'],
        ['Line moved 1+ toward the streak, to date', rec([x for x in hist if moved(x)]), ''],
        ['5+ game streaks, to date', rec([x for x in hist if int(x['length'] or 0) >= 5]), ''],
        ['Tonight', rec(G), 'a win = the streak broke' + extra(G)],
    ]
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
    page.update(graded=True, gradeDate=f'{mo}/{d}', finals=fin, notes=notes, summary={'tiles': tiles, 'calls': []},
                title=page.get('title', 'Prop streaks').replace(' · graded', '') + ' · graded')
    out = P.page_path(league, date, graded=True)
    P.write(page, out)
    log(f'graded {league} {date}: tonight {rec(G, "wl")}; season {tiles[0][1]}' + (f'; not final: {notfinal}' if notfinal else ''))
    return {'pending': len(notfinal), 'rows': len(G)}
