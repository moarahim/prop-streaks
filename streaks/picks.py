"""Saved picks: the page's Save button opens a prefilled GitHub issue; the picks workflow passes the
issue to save() (only for issues opened by the repo owner). Picks are stored in data/picks and graded
the next morning at the line and price saved with them.

The issue body is untrusted text: only the ```json block is read, and every pick must match a prop
on that night's page with the bet on the side against the streak. Nothing in it is executed.
"""
import json
import re

from . import espn, page as P
from .config import PICKS_DIR
from .util import et_time, parse_utc

TITLE_RE = re.compile(r'^Picks (NBA|NFL) (\d{4}-\d{2}-\d{2})$')
ODDS_RE = re.compile(r'^[+-]\d{2,5}$')
MAX_PICKS = 60


def path(league, date):
    return PICKS_DIR / f'{league}-{date}.json'


def load(league, date):
    f = path(league, date)
    return json.loads(f.read_text(encoding='utf-8')) if f.exists() else None


def attach(pg, league, date):
    """Put the saved picks (if any) on a PAGE dict."""
    d = load(league, date)
    if d:
        pg['picks'] = d['picks']
        pg['picksSaved'] = d.get('saved_et', '')
    return pg


def save(title, body, created_utc, issue=''):
    """Validate an issue and store its picks. Returns a one-line summary (used as the issue comment)."""
    m = TITLE_RE.match((title or '').strip())
    if not m:
        raise ValueError('Title must look like "Picks NBA 2026-12-03".')
    league, date = m.group(1).lower(), m.group(2)
    jm = re.search(r'```json\s*(\{.*?\})\s*```', body or '', re.S)
    if not jm:
        raise ValueError('No ```json block with picks in the issue body.')
    data = json.loads(jm.group(1))
    if data.get('league') != league or data.get('date') != date:
        raise ValueError('The picks inside the issue are for a different night than the title.')
    raw = data.get('picks')
    if not isinstance(raw, list) or not raw or len(raw) > MAX_PICKS:
        raise ValueError(f'Expected 1 to {MAX_PICKS} picks.')
    pg = P.read(P.page_path(league, date))
    if not pg:
        raise ValueError(f'No {league.upper()} page for {date}.')
    rows = {f'{r[1]}|{r[4]}': r for r in pg['props']}
    starts = {f"{e['away']}@{e['home']}": e['start'] for e in espn.scoreboard(league, date)}
    created = parse_utc(created_utc)
    out, bad = [], []
    for x in raw:
        k = str(x.get('k', ''))
        r = rows.get(k)
        bet = 'U' if r and r[9] == 'O' else 'O'
        try:
            line = float(x.get('line'))
        except (TypeError, ValueError):
            line = None
        odds = str(x.get('odds') or '').replace('−', '-')
        if not r or x.get('bet') != bet or line is None or (odds and not ODDS_RE.match(odds)):
            bad.append(k[:80] or '?')
            continue
        st = starts.get(r[0])
        out.append({'k': k, 'g': r[0], 'player': r[1], 'team': r[2], 'mkt': r[4], 'bet': bet, 'line': line, 'odds': odds,
                    'streak': r[9], 'length': r[10], 'late': bool(st and parse_utc(st) <= created)})
    if not out:
        raise ValueError('None of the picks matched a prop on that night\'s page: ' + '; '.join(bad[:5]))
    rec = {'league': league, 'date': date, 'issue': str(issue), 'saved_utc': created_utc,
           'saved_et': f"{et_time(created)} ET", 'picks': out, 'rejected': bad}
    PICKS_DIR.mkdir(parents=True, exist_ok=True)
    path(league, date).write_text(json.dumps(rec, indent=1, ensure_ascii=False) + '\n', encoding='utf-8', newline='\n')
    P.write(attach(pg, league, date), P.page_path(league, date))
    late = sum(p['late'] for p in out)
    return (f"Saved {len(out)} {league.upper()} pick{'s' if len(out) != 1 else ''} for {date}"
            + (f"; {late} saved after tip-off (still graded, flagged late)" if late else '')
            + (f"; {len(bad)} rejected: {', '.join(bad)}" if bad else '') + '. They are graded the next morning.')


def units(odds, verdict):
    if verdict == 'held':
        return -1.0
    if verdict != 'hit':
        return 0.0
    o = float(odds) if odds and ODDS_RE.match(odds) else -110.0
    return round(o / 100 if o > 0 else 100 / -o, 3)
