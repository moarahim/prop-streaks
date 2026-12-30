"""Write PAGE data into the template, read it back, and keep docs/index.html current."""
import csv
import html as H
import json
import re
import urllib.parse

from .config import DOCS, LEDGER, MIN_STREAK, PICKS_LEDGER, REPO, REVERSAL, RULE, TEMPLATE, VIEW_MIN_STREAK

PAGE_RE = re.compile(r'const PAGE = (\{.*?\});\nconst NS', re.S)


def page_path(league, date, graded=False):
    return DOCS / f"{league}-{date}-prop-streaks{'-graded' if graded else ''}.html"


def render(page):
    # Set here, not in slate.py, so every page written carries the current rule: grading and saving picks both
    # start from a pregame page that may have been built before the rule existed. None (NFL) = no highlight.
    blob = json.dumps({**page, 'rule': RULE.get(page['league'])}, separators=(',', ':'), ensure_ascii=False).replace('</', '<\\/')
    return TEMPLATE.read_text(encoding='utf-8').replace('__PAGE__', blob)


def write(page, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(page), encoding='utf-8', newline='\n')


def read(path):
    if not path.exists():
        return None
    m = PAGE_RE.search(path.read_text(encoding='utf-8'))
    return json.loads(m.group(1)) if m else None


def _rec(rows):
    g = [x for x in rows if x['verdict'] in ('hit', 'held')]
    h = sum(x['verdict'] == 'hit' for x in g)
    return f'{h}–{len(g) - h} · {round(100 * h / len(g))}%' if g else '–'


def _run_url(job):
    body = {'build': "Tap \"Submit new issue\" to update today's pages now (lines, prices, new props, injuries).",
            'grade': 'Tap "Submit new issue" to grade the last nights that still need it and update the records.'}[job]
    body += ' The issue gets a reply and closes itself when done, usually in 2 to 3 minutes.'
    return H.escape(f'https://github.com/{REPO}/issues/new?title={urllib.parse.quote("Run " + job)}&body={urllib.parse.quote(body)}')


def index():
    """docs/index.html: links to every page, newest first, plus the running records: by league, the rule's, the reversal signal's."""
    from . import reversal  # these two not at the top: they import this module
    from .grade import rule_records
    pages = sorted(DOCS.glob('*-prop-streaks.html'), reverse=True)
    led = list(csv.DictReader(open(LEDGER, encoding='utf-8'))) if LEDGER.exists() else []
    pk = list(csv.DictReader(open(PICKS_LEDGER, encoding='utf-8'))) if PICKS_LEDGER.exists() else []
    rec = []
    for lg in ('nba', 'nfl'):
        rows = [x for x in led if x['league'] == lg and not int(x.get('filler') or 0) and int(x['length'] or 0) >= MIN_STREAK]
        new = [x for x in rows if x['date'] >= '20261202']
        mine = [x for x in pk if x['league'] == lg]
        u = sum(float(x['units'] or 0) for x in mine)
        mr = f"{_rec(mine)} · {'+' if u > 0 else '−' if u < 0 else ''}{abs(u):.2f}u" if mine else '–'
        if rows or mine:
            rec.append(f'<tr><td>{lg.upper()}</td><td>{mr}</td><td>{_rec(new)}</td><td>{_rec(rows)}</td></tr>')
    rule = ''
    for lg, r in RULE.items():
        need = ', '.join(f'{m} {n}+' for m, n in r['minMove'].items())
        trs = ''.join(f'<tr><td>{label} ({what})</td>' + ''.join(f'<td>{v}</td>' for v in rc or ('none yet', '–', '–')) + '</tr>'
                      for label, what, rc in rule_records(led, lg))
        rule += f"""<h2>{lg.upper()} rule picks</h2>
<p>Cards marked "Rule pick": a streak of {r['minStreak']}+ games where tonight's line has moved from the streak's average line, toward the streak, by at least: {need}.
The bet is still the other side. 1 unit each at FanDuel's price; voids and pushes don't count. Two separate records, because the rule was found on the second one's games.</p>
<table><tr><th>Nights</th><th>W–L</th><th>Win %</th><th>Units</th></tr>{trs}</table>
"""
    rev = ''
    for lg, c in REVERSAL.items():
        rs, trs, n = reversal.records(led, lg), '', reversal.num
        cells = lambda label, r, *money: '<tr>' + ''.join(f'<td>{v}</td>' for v in (
            label, reversal.wl(r), r['void'] + r['push'], f"{r['hit']:.0f}%" if r['n'] else '–', *money)) + '</tr>'
        for sample, head in (('live', 'Live, at recorded prices'), ('backtest', 'Backtest, at recorded prices')):
            r = rs[sample]
            trs += f'<tr><th colspan="6">{head}' + (f" · {reversal.span(r['all'])}" if r['all']['n'] else ' · none graded yet') + '</th></tr>'
            if r['all']['n']:
                trs += ''.join(cells(label, r[t], n(r[t]['units'], 2, 'u'), n(r[t]['roi'], 1, '%') if r[t]['n'] else '–')
                               for t, label in ((1, 'Strong'), (2, 'Tier 2'), ('all', 'Both')))
            if r['all']['noprice']['n']:
                trs += f"<tr><th colspan=\"6\">{sample.capitalize()}, no price stored · {reversal.span(r['all']['noprice'])}</th></tr>"
                trs += ''.join(cells(label, r[t]['noprice'], '–', '–') for t, label in ((1, 'Strong'), (2, 'Tier 2'), ('all', 'Both')))
        mk = c['markets']
        rev += f"""<h2>{lg.upper()} Reversal Signal</h2>
<p>{', '.join(mk[:-1])} or {mk[-1]}, a streak of {c['minStreak']}+ games, tonight's line at least {c['minMove']:g} past the streak's average line in the streak's direction,
and at least one game of the streak that would have won the other side at tonight's line. Strong = {c['strongStreak']}+ games, tier 2 = {c['minStreak']}. 1 unit each at the recorded FanDuel price.
Live = the signal was on the page before the game. Backtest = worked out afterwards from stored pregame data, on the history the signal is based on. The two are never added together.</p>
<table class="rv"><tr><th></th><th>W–L</th><th>Void, push</th><th>Won</th><th>Units</th><th>ROI</th></tr>{trs}</table>
"""
    items = []
    for p in pages:
        m = re.match(r'(nba|nfl)-(\d{4}-\d{2}-\d{2})-prop-streaks\.html', p.name)
        if not m:
            continue
        g = p.with_name(p.name.replace('.html', '-graded.html'))
        link = f'<a href="{g.name}">graded</a> · <a href="{p.name}">pregame</a>' if g.exists() else f'<a href="{p.name}">tonight / pregame</a>'
        items.append(f'<li><b>{m.group(1).upper()}</b> {m.group(2)} · {link}</li>')
    out = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Prop streaks</title><style>
:root{{color-scheme:light dark;--ink:#0b0b0b;--muted:#6b6a66;--page:#f9f9f7;--line:#e1e0d9;--a:#2a78d6}}
@media (prefers-color-scheme:dark){{:root{{--ink:#f0efec;--muted:#a3a29c;--page:#0d0d0d;--line:#2c2c2a;--a:#3987e5}}}}
body{{margin:0;background:var(--page);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}}
.w{{max-width:720px;margin:0 auto;padding:20px 16px 48px}}h1{{font-size:20px;margin:0 0 4px}}h2{{font-size:15px;margin:18px 0 0}}p{{color:var(--muted);margin:4px 0 14px;font-size:13px}}
a{{color:var(--a)}}ul{{padding-left:18px}}li{{margin:4px 0}}table{{border-collapse:collapse;font-variant-numeric:tabular-nums;margin:6px 0 16px}}
p.run{{color:var(--ink)}}p.run a{{font-weight:600}}td,th{{padding:4px 12px 4px 0;border-bottom:1px solid var(--line);text-align:left}}th{{color:var(--muted);font-weight:500}}.rv td{{white-space:nowrap}}
</style></head><body><div class="w"><h1>Prop streaks</h1>
<p>Every verified FanDuel prop streak of {MIN_STREAK}+ games, and from Dec 19, 2026 of {VIEW_MIN_STREAK}+ (each page has a streak-length switch; this first table counts only {MIN_STREAK}+). The bet is the other side of the streak. Lines: FanDuel (via SharpAPI). Results: ESPN.
Check the line in the FanDuel app before betting. A pick wins when the streak breaks; break-even at −110 is 52.4%.</p>
<table><tr><th>League</th><th>Your saved picks</th><th>Every {MIN_STREAK}+ streak since Dec 2</th><th>Every {MIN_STREAK}+ streak, season</th></tr>{''.join(rec) or '<tr><td colspan=4>No graded nights yet</td></tr>'}</table>
{rev}{rule}<p class="run"><a href="{_run_url('build')}" target="_blank" rel="noopener">Update today's pages</a> · <a href="{_run_url('grade')}" target="_blank" rel="noopener">Grade last night</a>
<br>Each opens a prefilled GitHub issue; tap Submit. Only the repo owner can run these, at most 24 a day and 10 minutes apart.</p>
<p><a href="prop-streaks-ledger.csv">Every streak (CSV)</a>{' · <a href="picks-ledger.csv">Your picks (CSV)</a>' if pk else ''}</p>
<ul>{''.join(items) or '<li>No pages yet</li>'}</ul></div></body></html>
"""
    (DOCS / 'index.html').write_text(out, encoding='utf-8', newline='\n')
    for f in (LEDGER, PICKS_LEDGER):
        if f.exists():
            (DOCS / f.name).write_text(f.read_text(encoding='utf-8'), encoding='utf-8', newline='\n')


esc = H.escape
