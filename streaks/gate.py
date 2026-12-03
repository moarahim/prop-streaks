"""Limits on manual runs started from the page ("Run build" / "Run grade" issues).

Only the repo owner's issues reach this (the workflow checks first); this caps even the owner so a
stuck finger or a leaked habit can't burn the SharpAPI quota. The log is committed with the data.
"""
import json
from datetime import timedelta

from .config import DATA
from .util import et_date, now_utc, parse_utc, to_et

LOG = DATA / 'manual-runs.json'
MAX_PER_DAY = 24
COOLDOWN = timedelta(minutes=10)


def check_and_record(job):
    """Returns (ok, message). Records the run when allowed."""
    now = now_utc()
    day = et_date(now)
    log = json.loads(LOG.read_text(encoding='utf-8')) if LOG.exists() else {}
    runs = log.get(day, [])
    if len(runs) >= MAX_PER_DAY:
        return False, f'Not run: the limit of {MAX_PER_DAY} manual runs today is used up. It resets at midnight ET.'
    if runs:
        last = parse_utc(runs[-1]['at'])
        if now - last < COOLDOWN:
            wait = int((COOLDOWN - (now - last)).total_seconds() // 60) + 1
            t = to_et(last)
            return False, f"Not run: the last manual run was at {t.hour % 12 or 12}:{t.minute:02d} ET. Try again in {wait} min (runs are at least 10 min apart)."
    runs.append({'at': now.strftime('%Y-%m-%dT%H:%M:%SZ'), 'job': job})
    log = {d: v for d, v in log.items() if d >= et_date(now - timedelta(days=7))}
    log[day] = runs
    LOG.parent.mkdir(parents=True, exist_ok=True)
    LOG.write_text(json.dumps(log, indent=1) + '\n', encoding='utf-8', newline='\n')
    return True, f'Manual {job} started ({len(runs)} of {MAX_PER_DAY} today).'
