"""One-time import of SportsLine's FanDuel history (claude-code-handoff/backfill) into data/lines.

Maps SportsLine team codes to ESPN, SportsLine players to ESPN athlete ids, and every row to its
ESPN event id. Anything that can't be matched is reported, not guessed.
"""
import csv
from collections import defaultdict

from . import espn
from .config import season
from .lines import Lines
from .util import log, match_name, pool

SL2ESPN = {'nba': {'WAS': 'WSH', 'PHO': 'PHX', 'UTA': 'UTAH'}, 'nfl': {'JAC': 'JAX', 'WAS': 'WSH', 'LA': 'LAR'}}


def run(league, src, out_path):
    rows = list(csv.DictReader(open(src, encoding='utf-8')))
    tm = espn.team_by_abbr(league)
    ab = lambda c: SL2ESPN[league].get(c, c) if c else ''
    for c in {ab(r['away']) for r in rows} | {ab(r['home']) for r in rows}:
        if c not in tm:
            raise SystemExit(f'Unknown team code {c}')
    any_date = rows[0]['game_date_et']
    # Rosters and schedules for every team.
    ids = [t['id'] for t in tm.values()]
    rosters = dict(zip(ids, pool(ids, lambda i: espn.roster(league, i), 8)))
    scheds = dict(zip(ids, pool(ids, lambda i: espn.schedule(league, i, any_date), 8)))
    ev = {}
    for tid, games in scheds.items():
        me = espn.team_by_id(league)[tid]['abbr']
        for g in games:
            a, h = (g['opp'], me) if g['home'] else (me, g['opp'])
            ev[(g['d'], a, h)] = g['id']
            ev[(g['d'], frozenset((a, h)))] = g['id']
    # Players.
    by_pl = defaultdict(list)
    for r in rows:
        by_pl[r['sl_player_id']].append(r)
    all_roster = [a for rs in rosters.values() for a in rs]
    aid_of, report = {}, []
    for pid, rs in by_pl.items():
        name = rs[0]['player']
        known = {tm[ab(r['team'])]['id'] for r in rs if r['team']}
        cands = known or {tm[ab(r[k])]['id'] for r in rs for k in ('away', 'home')}
        a, how = match_name(name, [x for t in cands for x in rosters[t]])
        if not a:
            a, how = match_name(name, all_roster)
            how = 'other team roster ' + how if a else how
        if a:
            aid_of[pid] = (a['id'], a['team_id'])
            if how != 'exact':
                report.append(f'{name}: matched {a["name"]} ({how})')
            continue
        last_team = next((r['team'] for r in sorted(rs, key=lambda r: r['game_date_et'], reverse=True) if r['team']), '')
        sid = espn.search_athlete(league, name, tm[ab(last_team)]['name'] if last_team else None)
        if sid:
            aid_of[pid] = (sid, None)
            report.append(f'{name}: ESPN search -> athlete {sid} (not on a current roster)')
        else:
            report.append(f'{name}: NOT MATCHED, {len(rs)} rows skipped')
    # Rows.
    L = Lines(out_path)
    skipped, no_event = 0, 0
    for r in rows:
        if r['sl_player_id'] not in aid_of:
            skipped += 1
            continue
        aid, cur_team = aid_of[r['sl_player_id']]
        a, h = ab(r['away']), ab(r['home'])
        eid = ev.get((r['game_date_et'], a, h)) or ev.get((r['game_date_et'], frozenset((a, h))))
        if not eid:
            no_event += 1
        team = ab(r['team'])
        if not team and cur_team:
            ct = espn.team_by_id(league)[cur_team]['abbr']
            team = ct if ct in (a, h) else ''
        L.upsert({'league': league, 'game_date_et': r['game_date_et'], 'start_utc': r['start_utc'], 'espn_event_id': eid or '',
                  'away': a, 'home': h, 'team': team, 'espn_athlete_id': aid, 'player': r['player'], 'market': r['market'],
                  'line': r['fd_line'], 'over_odds': '', 'under_odds': '', 'source': 'sportsline-fd-history', 'captured_utc': '2026-12-02'})
    L.save()
    log(f'{league}: {len(rows)} backfill rows -> {len(L.rows)} stored; {skipped} skipped (unmatched player); {no_event} without an ESPN event id')
    for x in report:
        log('  ' + x)
    return report
