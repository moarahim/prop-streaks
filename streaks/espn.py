"""ESPN public JSON: teams, scoreboard, schedules, rosters, game logs, injuries. No key needed."""
import re
import threading
import urllib.parse

from .config import SPORT, season
from .util import et_date, get_json, norm

_cache, _lock = {}, threading.Lock()


def _get(url):
    with _lock:
        if url in _cache:
            return _cache[url]
    j = get_json(url)
    with _lock:
        _cache[url] = j
    return j


def api(league):
    return f'https://site.api.espn.com/apis/site/v2/sports/{SPORT[league]}/{league}'


def web(league):
    return f'https://site.web.api.espn.com/apis/common/v3/sports/{SPORT[league]}/{league}'


def teams(league):
    j = _get(api(league) + '/teams')
    out = []
    for t in (j or {}).get('sports', [{}])[0].get('leagues', [{}])[0].get('teams', []):
        t = t['team']
        out.append({'id': t['id'], 'abbr': t['abbreviation'], 'name': t['displayName'], 'mascot': t.get('name', ''), 'location': t.get('location', '')})
    if not out:
        raise RuntimeError('ESPN teams list is empty for ' + league)
    return out


def team_by_abbr(league):
    return {t['abbr']: t for t in teams(league)}


def team_by_id(league):
    return {t['id']: t for t in teams(league)}


def find_team(league, name, mascot=''):
    """Match another source's team by full name, then by mascot."""
    ts = teams(league)
    for t in ts:
        if norm(t['name']) == norm(name):
            return t
    for t in ts:
        if mascot and norm(t['mascot']) == norm(mascot):
            return t
    last = norm(name).split(' ')[-1] if name else ''
    hits = [t for t in ts if norm(t['mascot']).split(' ')[-1] == last]
    return hits[0] if len(hits) == 1 else None


def scoreboard(league, date):
    """Events on an ET date 'YYYY-MM-DD'."""
    j = _get(f"{api(league)}/scoreboard?dates={date.replace('-', '')}")
    out = []
    for e in (j or {}).get('events', []):
        c = e['competitions'][0]
        cs = c.get('competitors', [])
        a = next((x for x in cs if x.get('homeAway') == 'away'), {})
        h = next((x for x in cs if x.get('homeAway') == 'home'), {})
        out.append({
            'id': e['id'], 'start': e['date'], 'state': e.get('status', {}).get('type', {}).get('state'),
            'away': a.get('team', {}).get('abbreviation'), 'home': h.get('team', {}).get('abbreviation'),
            'away_id': a.get('team', {}).get('id'), 'home_id': h.get('team', {}).get('id'),
            'score': f"{a.get('score')}-{h.get('score')}", 'neutral': bool(c.get('neutralSite')),
            'seasontype': e.get('season', {}).get('type'),
        })
    return sorted(out, key=lambda x: x['start'])


def schedule(league, team_id, date):
    """Completed regular-season games of a team, newest first (all dates; filter by caller)."""
    s = season(league, date)[0]
    j = _get(f'{api(league)}/teams/{team_id}/schedule?season={s}&seasontype=2')
    out = []
    for e in (j or {}).get('events', []):
        c = e['competitions'][0]
        if not c.get('status', {}).get('type', {}).get('completed'):
            continue
        cs = c.get('competitors', [])
        me = next((x for x in cs if x.get('team', {}).get('id') == str(team_id)), None)
        op = next((x for x in cs if x.get('team', {}).get('id') != str(team_id)), None)
        opp = (op or {}).get('team', {}).get('abbreviation')
        home = (me or {}).get('homeAway') == 'home'
        short = e.get('shortName', '')
        out.append({'id': e['id'], 'd': et_date(e['date']), 'opp': opp or '?', 'opp_id': (op or {}).get('team', {}).get('id'),
                    'home': home, 'neutral': bool(c.get('neutralSite')) or ' VS ' in short})
    return sorted(out, key=lambda g: g['d'], reverse=True)


def roster(league, team_id):
    j = _get(f'{api(league)}/teams/{team_id}/roster')
    out = []
    for g in (j or {}).get('athletes', []):
        for a in g.get('items', [g]):
            if 'id' in a:
                out.append({'id': a['id'], 'name': a.get('fullName') or a.get('displayName', ''),
                            'pos': (a.get('position') or {}).get('abbreviation', ''), 'team_id': str(team_id)})
    return out


def gamelog(league, aid, date):
    """{event_id: {'d': ET date, 's': {stat: value}, 'opp_id', 'opp', 'at'}} for the regular season of
    `date`'s season. opp_id / opp (abbreviation) / at ('@' or 'vs') are '' when ESPN leaves them out."""
    s, label = season(league, date)
    g = _get(f'{web(league)}/athletes/{aid}/gamelog?season={s}')
    if g is None:
        return None
    nm, out = g.get('names', []), {}
    for st in g.get('seasonTypes', []):
        if not re.search(re.escape(label) + ' Regular Season', st.get('displayName', ''), re.I):
            continue
        for c in st.get('categories', []):
            for e in c.get('events', []) or []:
                ev = g.get('events', {}).get(e['eventId'])
                stats = dict(zip(nm, e.get('stats', [])))
                op = (ev or {}).get('opponent') or {}
                out[e['eventId']] = {'d': et_date(ev['gameDate']) if ev else None, 's': stats, 'opp_id': str(op.get('id') or ''),
                                     'opp': op.get('abbreviation') or '', 'at': (ev or {}).get('atVs') or ''}
    return out


def injuries(league):
    """({athlete_id: rec}, {normalized name: rec}) from the league-wide feed."""
    j = _get(api(league) + '/injuries')
    by_id, by_name = {}, {}
    for t in (j or {}).get('injuries', []):
        for it in t.get('injuries', []):
            ath = it.get('athlete', {})
            href = ((ath.get('links') or [{}])[0]).get('href', '')
            m = re.search(r'/id/(\d+)', href)
            rec = {'st': it.get('status', ''), 'type': (it.get('details') or {}).get('type', ''),
                   'news': it.get('shortComment', ''), 'date': (it.get('date') or '')[:16]}
            if m:
                by_id[m.group(1)] = rec
            if ath.get('displayName'):
                by_name[norm(ath['displayName'])] = rec
    return by_id, by_name


def search_athlete(league, name, team_name=None):
    uid = {'nba': 'l:46~', 'nfl': 'l:28~'}[league]
    j = _get('https://site.web.api.espn.com/apis/search/v2?limit=10&query=' + urllib.parse.quote(name))
    cs = [c for r in (j or {}).get('results', []) for c in r.get('contents', [])
          if uid in c.get('uid', '') and re.search(r'~a:\d+', c.get('uid', ''))]
    cs = [c for c in cs if norm(c.get('displayName', '')) == norm(name)] or cs
    pick = next((c for c in cs if team_name and c.get('subtitle') == team_name), None) or (cs[0] if len(cs) == 1 else None)
    return re.search(r'a:(\d+)', pick['uid']).group(1) if pick else None
