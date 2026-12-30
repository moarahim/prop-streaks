"""python -m streaks <command>

  build    [--league nba|nfl|all] [--date YYYY-MM-DD]   morning build: props, streaks, page, capture lines
  refresh  [--league ...]                               same, only inside the pregame window (2h before first game -> last tip)
  grade    [--league ...] [--date YYYY-MM-DD]           grade a night (default: the last 3 nights that need it)
  rebuild  --league nba --date 2026-11-30 [--out f.html] past night from stored lines + ESPN (acceptance check)
  gaps     [--league ...] [--since 2026-12-02]          nights with finished games but no stored lines
  index                                                 rewrite docs/index.html
  backfill-signals                                      fill the reversal columns of ledger rows that have none
  import-backfill                                       one-time: claude-code-handoff/backfill -> data/lines
"""
import argparse
import os
import sys
from datetime import datetime, timedelta

from . import espn, grade, page as P, picks, reversal, sharp, slate
from .config import REPO, ROOT, lines_file
from .lines import Lines
from .util import et_date, log, now_utc, parse_utc, today_et

WINDOW = timedelta(hours=2, minutes=15)


def leagues(a):
    return ['nba', 'nfl'] if a in (None, 'all') else [a]


def in_window(league, date):
    sb = [e for e in espn.scoreboard(league, date) if e['seasontype'] in (2, None)]
    pre = [e for e in sb if e['state'] == 'pre']
    if not pre:
        return False, 'no games left to start'
    first = min(parse_utc(e['start']) for e in sb)
    if now_utc() < first - WINDOW:
        return False, f'first game at {first:%H:%M} UTC, window not open yet'
    return True, ''


def cmd_build(args, refresh=False):
    date = args.date or today_et()
    for lg in leagues(args.league):
        path = P.page_path(lg, date)
        if refresh and path.exists():
            ok, why = in_window(lg, date)
            if not ok:
                log(f'{lg} {date}: skip refresh ({why})')
                continue
        L = Lines(lines_file(lg, date))
        pg, capture, info = slate.build(lg, date, L, source='sharp', prev=P.read(path))
        if pg is None:
            log(f'{lg} {date}: {info["reason"]}')
            continue
        for r in capture:
            L.upsert(r)
        L.save()
        if info.get('unmatched'):
            pg['notes'].append(f"{len(info['unmatched'])} FanDuel prop name(s) didn't match an ESPN roster and were left out: "
                               + '; '.join(info['unmatched'][:12]) + ('…' if len(info['unmatched']) > 12 else ''))
            for u in info['unmatched']:
                log('  unmatched: ' + u)
        if info.get('one_sided'):
            log(f"  {info['one_sided']} one-sided props skipped (no Over/Under pair at one line)")
        if info.get('no_gamelog'):
            log('  no ESPN game log: ' + ', '.join(sorted(set(info['no_gamelog']))))
        pg['repo'] = REPO
        picks.attach(pg, lg, date)
        reversal.attach(pg)
        P.write(pg, path)
        log(f'wrote {path.relative_to(ROOT)}')
    P.index()
    log(f'SharpAPI requests this run: {sharp.REQUESTS[0]}')


def cmd_grade(args):
    for lg in leagues(args.league):
        days = [args.date] if args.date else [et_date(now_utc() - timedelta(days=i)) for i in (1, 2, 3)]
        for d in days:
            src, out = P.page_path(lg, d), P.page_path(lg, d, graded=True)
            if not src.exists():
                continue
            g = P.read(out)
            if g and not args.date and not any(n.startswith('Not final') or n.startswith('No ESPN log') for n in g.get('notes', [])):
                continue
            grade.run(lg, d)
    P.index()


def cmd_rebuild(args):
    L = Lines(lines_file(args.league, args.date))
    pg, _, info = slate.build(args.league, args.date, L, source='history')
    pg['title'] += ' · rebuilt'
    pg['notes'].append("Rebuilt from stored FanDuel history: tonight's line here is FanDuel's line as recorded after the game, so prices aren't shown.")
    pg['fd'] = {}
    out = args.out or str(ROOT / 'out' / f'{args.league}-{args.date}-rebuild.html')
    from pathlib import Path
    P.write(pg, Path(out))
    log(f'wrote {out}: {len(pg["props"])} streaks')


def cmd_gaps(args):
    since = args.since
    end = et_date(now_utc() - timedelta(days=1))
    for lg in leagues(args.league):
        d = datetime.strptime(since, '%Y-%m-%d')
        missing = []
        while d.strftime('%Y-%m-%d') <= end:
            ds = d.strftime('%Y-%m-%d')
            L = Lines(lines_file(lg, ds))
            have = {r['espn_event_id'] for r in L.rows.values() if r['game_date_et'] == ds}
            for e in espn.scoreboard(lg, ds):
                if e['seasontype'] == 2 and e['state'] == 'post' and e['id'] not in have:
                    missing.append(f"{ds} {e['away']}@{e['home']}")
            d += timedelta(days=1)
        print(f'{lg.upper()}: ' + (f'{len(missing)} finished game(s) with no stored lines:\n  ' + '\n  '.join(missing) if missing else 'no gaps'))


def cmd_save_picks(args):
    """Called by the picks workflow with the issue in environment variables (never on the command line)."""
    try:
        msg = picks.save(os.environ.get('ISSUE_TITLE', ''), os.environ.get('ISSUE_BODY', ''),
                         os.environ.get('ISSUE_CREATED', ''), os.environ.get('ISSUE_NUMBER', ''))
        ok = True
    except (ValueError, KeyError, TypeError) as e:
        msg, ok = f'Not saved: {e}', False
    P.index()
    print(msg)
    out = os.environ.get('GITHUB_OUTPUT')
    if out:
        with open(out, 'a', encoding='utf-8') as f:
            f.write(f"ok={'true' if ok else 'false'}\n")
            f.write(f"message={msg.replace(chr(10), ' ')}\n")
    return 0


def cmd_gate(args):
    """Owner's "Run build" / "Run grade" issue: check the daily cap and cooldown, record the run."""
    from . import gate
    job = (os.environ.get('ISSUE_TITLE', '').strip().removeprefix('Run ').strip().lower())
    if job not in ('build', 'grade'):
        ok, msg = False, 'Not run: the title must be "Run build" or "Run grade".'
    else:
        ok, msg = gate.check_and_record(job)
    print(msg)
    out = os.environ.get('GITHUB_OUTPUT')
    if out:
        with open(out, 'a', encoding='utf-8') as f:
            f.write(f"ok={'true' if ok else 'false'}\njob={job if ok else ''}\nmessage={msg}\n")
    return 0


def cmd_backfill(args):
    from . import backfill
    src = ROOT.parent / 'claude-code-handoff' / 'backfill'
    backfill.run('nba', src / 'nba-fanduel-lines-2026-27.csv', lines_file('nba', '2026-12-01'))
    backfill.run('nfl', src / 'nfl-fanduel-lines-2026.csv', lines_file('nfl', '2026-12-01'))


def main(argv=None):
    ap = argparse.ArgumentParser(prog='streaks', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['build', 'refresh', 'grade', 'rebuild', 'gaps', 'index', 'backfill-signals', 'import-backfill', 'save-picks', 'gate'])
    ap.add_argument('--league', default='all')
    ap.add_argument('--date')
    ap.add_argument('--out')
    ap.add_argument('--since', default='2026-12-02')
    a = ap.parse_args(argv)
    {'build': lambda: cmd_build(a), 'refresh': lambda: cmd_build(a, refresh=True), 'grade': lambda: cmd_grade(a),
     'rebuild': lambda: cmd_rebuild(a), 'gaps': lambda: cmd_gaps(a), 'index': P.index, 'backfill-signals': reversal.backfill, 'import-backfill': lambda: cmd_backfill(a),
     'save-picks': lambda: cmd_save_picks(a), 'gate': lambda: cmd_gate(a)}[a.cmd]()


if __name__ == '__main__':
    sys.exit(main())
