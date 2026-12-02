"""HTTP, Eastern-time and name helpers. Standard library only."""
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36'


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def get_json(url, headers=None, tries=3, timeout=30):
    """GET JSON. Returns None on 404 or after repeated failures."""
    h = {'User-Agent': UA, 'Accept': 'application/json'}
    h.update(headers or {})
    for a in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
        except Exception:
            pass
        time.sleep(0.5 * (a + 1))
    log('fetch failed:', url)
    return None


def pool(items, fn, workers=8):
    with ThreadPoolExecutor(workers) as ex:
        return list(ex.map(fn, items))


# ---- Eastern time without tzdata (US rules: DST from 2nd Sunday of March to 1st Sunday of November).
def _et_offset(u):
    y = u.year
    m = datetime(y, 3, 8, tzinfo=timezone.utc)
    start = m + timedelta(days=(6 - m.weekday()) % 7, hours=7)
    n = datetime(y, 11, 1, tzinfo=timezone.utc)
    end = n + timedelta(days=(6 - n.weekday()) % 7, hours=6)
    return timedelta(hours=-4 if start <= u < end else -5)


def parse_utc(s):
    s = s.replace('Z', '+00:00')
    if re.search(r'T\d\d:\d\d\+', s):
        s = s.replace('+', ':00+', 1)
    d = datetime.fromisoformat(s)
    return d.astimezone(timezone.utc) if d.tzinfo else d.replace(tzinfo=timezone.utc)


def to_et(u):
    if isinstance(u, str):
        u = parse_utc(u)
    return (u + _et_offset(u)).replace(tzinfo=None)


def et_date(u):
    return to_et(u).strftime('%Y-%m-%d')


def et_time(u):
    t = to_et(u)
    return f"{t.hour % 12 or 12}:{t.minute:02d} {'AM' if t.hour < 12 else 'PM'}"


def now_utc():
    return datetime.now(timezone.utc)


def today_et():
    return et_date(now_utc())


# ---- Names
def norm(s):
    s = unicodedata.normalize('NFD', (s or '').lower())
    s = ''.join(c for c in s if unicodedata.category(c) != 'Mn')
    s = re.sub(r"[.'’`]", '', s).replace('-', ' ')
    s = re.sub(r'\b(jr|sr|ii|iii|iv|v)\b', '', s)
    return re.sub(r'\s+', ' ', s).strip()


def match_name(name, roster):
    """roster: list of dicts with id, name. Exact normalized name, else first initial + last name.
    Returns (athlete, how) or (None, reason)."""
    nn = norm(name)
    hit = [a for a in roster if norm(a['name']) == nn]
    if len(hit) == 1:
        return hit[0], 'exact'
    parts = nn.split(' ')
    if len(parts) >= 2:
        last, fi = ' '.join(parts[1:]), parts[0][:1]
        h2 = [a for a in roster if ' '.join(norm(a['name']).split(' ')[1:]) == last and norm(a['name'])[:1] == fi]
        if len(h2) == 1:
            return h2[0], 'initial+last'
        if len(h2) > 1:
            return None, 'ambiguous: ' + ', '.join(a['name'] for a in h2)
    return None, 'no roster match' if not hit else 'ambiguous'
