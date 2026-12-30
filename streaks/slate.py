"""Build one league's slate: tonight's props -> verified streaks -> PAGE data for the template."""
from collections import Counter
from datetime import datetime

from . import compute, espn, reversal, sharp
from .config import MARKETS, MIN_STREAK, VIEW_MIN_STREAK, season
from .util import et_date, et_time, log, match_name, now_utc, parse_utc, pool, to_et


def _team_of(league, date, row, sb_ev, gl):
    """ESPN team id of a history row's player: stored team, else roster, else game-log overlap."""
    tm = espn.team_by_abbr(league)
    if row.get('team') in tm:
        return tm[row['team']]['id']
    ids = [sb_ev['away_id'], sb_ev['home_id']]
    for t in ids:
        if any(a['id'] == row['espn_athlete_id'] for a in espn.roster(league, t)):
            return t
    played = set((gl or {}).keys())
    best = max(ids, key=lambda t: len(played & {g['id'] for g in espn.schedule(league, t, date)}))
    return best


def props_from_sharp(league, date, sb):
    """Tonight's FanDuel props from SharpAPI, matched to ESPN events, teams and athletes."""
    raw = sharp.props(league)
    paired, one_sided = sharp.pair_props(raw, league)
    # Games in the feed with the same home and away teams, for placing games that have no start time.
    teams = {}
    for p in paired:
        teams.setdefault(p['event_id'], (p['home'].get('name', ''), p['away'].get('name', '')))
    same_pair = Counter(teams.values())
    out, unmatched, other_day, placed, not_tonight, ambiguous = [], [], 0, set(), set(), set()
    for p in paired:
        if p['start'] and et_date(p['start']) != date:
            other_day += 1
            continue
        h = espn.find_team(league, p['home'].get('name', ''), p['home'].get('mascot', ''))
        a = espn.find_team(league, p['away'].get('name', ''), p['away'].get('mascot', ''))
        if p['start']:
            ev = next((e for e in sb if h and a and {e['away_id'], e['home_id']} == {a['id'], h['id']}), None)
        elif same_pair[teams[p['event_id']]] > 1:
            # No start time and two games in the feed with this home and away team: can't tell which is tonight's.
            ambiguous.add(p['event_id'])
            continue
        else:
            # No start time (SharpAPI from Dec 20, 2026): tonight's game is the one ESPN lists today with the same
            # home and away teams. Anything else is another night's game.
            ev = next((e for e in sb if h and a and e['home_id'] == h['id'] and e['away_id'] == a['id']), None)
            if ev:
                placed.add(p['event_id'])
            elif h and a:
                not_tonight.add(p['event_id'])
                continue
        if not ev:
            unmatched.append(f"{p['player']}: no ESPN game for {p['away'].get('name')} @ {p['home'].get('name')}")
            continue
        ros = espn.roster(league, ev['away_id']) + espn.roster(league, ev['home_id'])
        ath, how = match_name(p['player'], ros)
        if not ath:
            unmatched.append(f"{p['player']} ({ev['away']}@{ev['home']}): {how}")
            continue
        out.append({'ev': ev, 'aid': ath['id'], 'name': ath['name'], 'team_id': ath['team_id'], 'pos': ath['pos'], 'mkt': p['mkt'],
                    'line': p['line'], 'over': p['over_odds'], 'under': p['under_odds'], 'updated': p['updated'], 'sharp_name': p['player']})
    unmatched = sorted(set(unmatched))
    if placed or not_tonight or ambiguous:
        log(f'  SharpAPI: no start time on {len(placed) + len(not_tonight) + len(ambiguous)} event(s): {len(placed)} matched to tonight\'s ESPN games '
            f'by home and away team, {len(not_tonight)} not on tonight\'s slate, {len(ambiguous)} left out (two games with the same home and away team)')
    return out, {'one_sided': one_sided, 'unmatched': unmatched, 'rows': len(raw), 'no_start': len(placed) + len(not_tonight) + len(ambiguous)}


def props_from_history(league, date, sb, lines):
    """Rebuild mode: use the stored lines for `date` as that night's props."""
    by_ev = {e['id']: e for e in sb}
    rows = [r for r in lines.rows.values() if r['game_date_et'] == date and r['market'] in MARKETS[league]]
    aids = sorted({r['espn_athlete_id'] for r in rows})
    gls = dict(zip(aids, pool(aids, lambda a: espn.gamelog(league, a, date))))
    out = []
    for r in rows:
        ev = by_ev.get(r['espn_event_id'])
        if not ev:
            continue
        tid = _team_of(league, date, r, ev, gls.get(r['espn_athlete_id']))
        out.append({'ev': ev, 'aid': r['espn_athlete_id'], 'name': r['player'], 'team_id': tid, 'pos': '', 'mkt': r['market'],
                    'line': float(r['line']), 'over': r['over_odds'], 'under': r['under_odds'], 'updated': ''})
    return out, {'one_sided': 0, 'unmatched': [], 'rows': len(rows)}


def build(league, date, lines, source='sharp', prev=None):
    """Returns (page dict, capture rows, info). prev = previous PAGE for this slate (keeps started games)."""
    sb = [e for e in espn.scoreboard(league, date) if e['seasontype'] in (2, None)]
    if not sb:
        return None, [], {'reason': 'no regular-season games'}
    tbi = espn.team_by_id(league)
    if source == 'sharp':
        pre = [e for e in sb if e['state'] == 'pre']
        props, info = props_from_sharp(league, date, pre) if pre else ([], {'one_sided': 0, 'unmatched': [], 'rows': 0})
    else:
        props, info = props_from_history(league, date, sb, lines)
    # ESPN data for every player and team.
    aids = sorted({p['aid'] for p in props})
    tids = sorted({p['team_id'] for p in props})
    gls = dict(zip(aids, pool(aids, lambda a: espn.gamelog(league, a, date))))
    scheds = dict(zip(tids, pool(tids, lambda t: espn.schedule(league, t, date))))
    inj_id, inj_nm = espn.injuries(league) if source == 'sharp' else ({}, {})
    rows, fd, ids, sx, sig, capture = [], {}, {}, {}, {}, []
    now = now_utc()
    for p in props:
        ev, team = p['ev'], tbi[p['team_id']]['abbr']
        g = f"{ev['away']}@{ev['home']}"
        if source == 'sharp' and parse_utc(ev['start']) > now:
            capture.append({'league': league, 'game_date_et': date, 'start_utc': ev['start'], 'espn_event_id': ev['id'], 'away': ev['away'],
                            'home': ev['home'], 'team': team, 'espn_athlete_id': p['aid'], 'player': p['name'], 'market': p['mkt'],
                            'line': p['line'], 'over_odds': p['over'], 'under_odds': p['under'], 'source': 'sharpapi-fd',
                            'captured_utc': now.strftime('%Y-%m-%dT%H:%M:%SZ')})
        if gls.get(p['aid']) is None:
            info.setdefault('no_gamelog', []).append(p['name'])
            continue
        seq = compute.sequence(league, date, p['aid'], p['mkt'], scheds.get(p['team_id'], []), gls[p['aid']], lines)
        d, n = compute.streak(seq)
        if n < VIEW_MIN_STREAK:
            continue
        inj = inj_id.get(p['aid']) or inj_nm.get(_n(p['name']))
        status = f"{inj['st']}{' (' + inj['type'].lower() + ')' if inj['type'] else ''}" if inj and inj['st'] and inj['st'] != 'Active' else ''
        today = '@' + ev['home'] if team == ev['away'] else ev['away']
        opp_id, opp = (ev['home_id'], ev['home']) if team == ev['away'] else (ev['away_id'], ev['away'])
        rows.append([g, p['name'], team, p['pos'], p['mkt'], p['line'], None, None, None, d, n,
                     compute.line_move(p['line'], seq, n), today, compute.chart(seq, n), status, ''])
        fd[f"{p['name']}|{p['mkt']}"] = [p['line'], p['over'], p['under']]
        s = reversal.signal(league, p['mkt'], p['line'], d, n, [(q['line'], q['res']) for q in seq[:n]], p['over'], p['under'], live=source == 'sharp')
        if s:
            sig[f"{p['name']}|{p['mkt']}"] = s
        # [season average to date, games played, earlier streaks this season, last game vs tonight's opponent].
        # Pages built before Dec 19, 2026 have a number at [2] (straight games vs tonight's line, dropped).
        sa, gp = compute.season_avg(league, p['mkt'], gls[p['aid']], date)
        sx[f"{p['name']}|{p['mkt']}"] = [sa, gp, compute.prev_streaks(seq, n, VIEW_MIN_STREAK),
                                         compute.last_vs(league, p['mkt'], p['aid'], date, opp_id, opp, seq, gls[p['aid']], lines)]
        ids[f"{p['name']}|{team}"] = p['aid']
    # Keep props of games that already started from the previous build of this slate: line, prices and reversal
    # signal stay as they were in the last build before the start.
    state = {f"{e['away']}@{e['home']}": e['state'] for e in sb}
    if prev and source == 'sharp':
        for r in prev.get('props', []):
            if state.get(r[0]) != 'pre':
                rows.append(r)
                k = f'{r[1]}|{r[4]}'
                if k in prev.get('fd', {}):
                    fd[k] = prev['fd'][k]
                if k in prev.get('stats', {}):
                    sx[k] = prev['stats'][k]
                s = prev.get('signals', {}).get(k) or reversal.from_row(league, r, fd.get(k))
                if s:
                    sig[k] = s
                ik = f'{r[1]}|{r[2]}'
                if ik in prev.get('ids', {}):
                    ids[ik] = prev['ids'][ik]
    gi = {f"{e['away']}@{e['home']}": i for i, e in enumerate(sb)}
    rows.sort(key=lambda r: (gi.get(r[0], 99), -r[10], r[1], r[4]))
    s, label = season(league, date)
    d0 = datetime.strptime(date, '%Y-%m-%d')
    pulled = to_et(now)
    page = {
        'title': f"{league.upper()} prop streaks · {d0.strftime('%a %b')} {d0.day}",
        'league': league, 'slate': date.replace('-', ''), 'date': f"{d0.strftime('%A, %b')} {d0.day}",
        'pulled': f"{pulled.strftime('%b')} {pulled.day}, {et_time(now)} ET", 'season': label, 'espn': {'season': s, 'label': label},
        'minStreak': MIN_STREAK, 'viewMin': VIEW_MIN_STREAK, 'games': [[f"{e['away']}@{e['home']}", et_time(e['start'])] for e in sb],
        'notes': [], 'gameNotes': {}, 'props': rows, 'fd': fd, 'stats': sx, 'signals': sig, 'ids': ids, 'source': source,
        'freeData': True, 'state': state,
    }
    nk = sum(r[10] >= MIN_STREAK for r in rows)
    info.update(props=len(props), streaks=nk, short=len(rows) - nk)
    log(f"{league} {date}: {len(props)} props, {nk} streaks of {MIN_STREAK}+ and {len(rows) - nk} of {VIEW_MIN_STREAK}-{MIN_STREAK - 1}, "
        f"{len(capture)} lines to capture"
        + (f", {len(info['unmatched'])} unmatched" if info.get('unmatched') else ''))
    return page, capture, info


def _n(s):
    from .util import norm
    return norm(s)
