"""SharpAPI free tier: tonight's FanDuel player props (main lines, pregame).

The key comes from the SHARPAPI_KEY environment variable (GitHub secret) or, locally, from a
sharpapi_key.txt file (path in SHARPAPI_KEY_FILE, else the repo's parent folder). The key is only
ever sent in the X-API-Key header to api.sharpapi.io and is never logged or written anywhere.
"""
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .config import ROOT, SHARP_MARKETS
from .util import log

BASE = 'https://api.sharpapi.io/api/v1'
MIN_GAP = 6.0          # seconds between requests: free tier allows 12 a minute
_last = [0.0]
REQUESTS = [0]


def _key():
    k = os.environ.get('SHARPAPI_KEY', '').strip()
    if k:
        return k
    f = Path(os.environ.get('SHARPAPI_KEY_FILE', ROOT.parent / 'sharpapi_key.txt'))
    if f.exists():
        return f.read_text(encoding='utf-8').strip()
    raise SystemExit('No SharpAPI key: set SHARPAPI_KEY or SHARPAPI_KEY_FILE.')


def _get(path):
    key = _key()
    for attempt in range(4):
        wait = _last[0] + MIN_GAP - time.time()
        if wait > 0:
            time.sleep(wait)
        _last[0] = time.time()
        REQUESTS[0] += 1
        req = urllib.request.Request(f'{BASE}/{path}', headers={'X-API-Key': key, 'Accept': 'application/json', 'User-Agent': 'prop-streaks'})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            # Never echo the request headers; only the status and path.
            log(f'SharpAPI HTTP {e.code} on /{path.split("?")[0]} (attempt {attempt + 1})')
            if e.code in (401, 403):
                raise SystemExit(f'SharpAPI refused the request (HTTP {e.code}). Check the key / tier.')
            if e.code == 429:
                time.sleep(float(e.headers.get('Retry-After') or 15))
        except Exception as e:  # network
            log(f'SharpAPI error on /{path.split("?")[0]}: {type(e).__name__}')
            time.sleep(5)
    raise RuntimeError('SharpAPI request kept failing: /' + path.split('?')[0])


def props(league, max_pages=25):
    """All FanDuel main-line pregame prop rows for the league (every upcoming game)."""
    q = f'odds?league={league}&sportsbook=fanduel&market=props&is_main_line=true&is_live=false&limit=200'
    rows, cursor = [], None
    for _ in range(max_pages):
        j = _get(q + (f'&cursor={urllib.parse.quote(cursor)}' if cursor else ''))
        rows += j.get('data', [])
        pg = j.get('pagination', {})
        if not pg.get('has_more') or not pg.get('next_cursor'):
            break
        cursor = pg['next_cursor']
    log(f'SharpAPI {league}: {len(rows)} rows, {REQUESTS[0]} requests so far')
    return rows


def _start(r):
    """A row's event start (ISO 8601), or '' when the row has none. SharpAPI's odds rows carry it as
    event_start_time, which its own SDKs treat as optional: rows without it reached us on Dec 20, 2026."""
    return r.get('event_start_time') or r.get('start_time') or r.get('eventStartTime') or ''


def _team(r, side):
    """{'name', 'mascot'} for the row's home or away team: the structured ref when present (SharpAPI calls it
    optional), else the plain home_team / away_team name."""
    t = r.get(side) if isinstance(r.get(side), dict) else {}
    return {'name': t.get('name') or r.get(f'{side}_team') or '', 'mascot': t.get('mascot') or ''}


def pair_props(rows, league):
    """Collapse over/under rows into one prop per (event, player, market). Keeps only props with
    both an Over and an Under price at the same line. Returns (props, one_sided_count).
    A prop's start comes from any of its event's rows; it stays '' if none of them has one."""
    mk = SHARP_MARKETS[league]
    by, starts = {}, {}
    for r in rows:
        if _start(r) and r.get('event_id'):
            starts.setdefault(r['event_id'], _start(r))
    missing = next((r for r in rows if not _start(r)), None)
    if missing is not None:
        # Field names only (no values), so the log shows what the rows carry now.
        log('  SharpAPI rows without a start time have fields: ' + ', '.join(sorted(missing)))
    for r in rows:
        m = mk.get(r.get('market_type'))
        if not m or r.get('sportsbook') != 'fanduel' or r.get('is_live') or not r.get('player_name'):
            continue
        if r.get('is_main_line') is False or r.get('is_alternate_line'):
            continue
        if not r.get('event_id'):
            continue
        k = (r['event_id'], r['player_name'], m)
        d = by.setdefault(k, {'event_id': r['event_id'], 'start': starts.get(r['event_id'], ''), 'player': r['player_name'], 'mkt': m,
                              'home': _team(r, 'home'), 'away': _team(r, 'away'), 'over': {}, 'under': {}, 'updated': ''})
        side = r.get('selection_type')
        if side in ('over', 'under') and r.get('line') is not None:
            d[side][float(r['line'])] = r.get('odds_american')
            d['updated'] = max(d['updated'], r.get('price_updated_at') or '')
    out, one_sided = [], 0
    for d in by.values():
        both = sorted(set(d['over']) & set(d['under']))
        if len(both) != 1:
            one_sided += 1
            continue
        ln = both[0]
        d.update(line=ln, over_odds=_fmt(d['over'][ln]), under_odds=_fmt(d['under'][ln]))
        del d['over'], d['under']
        out.append(d)
    return out, one_sided


def _fmt(o):
    if o is None:
        return ''
    o = int(round(float(o)))
    return f'+{o}' if o > 0 else str(o)
