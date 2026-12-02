"""Line history: one row per game, player and market, keyed by ESPN ids.

Past rows never change. Today's rows from SharpAPI are overwritten by each pregame refresh, so the
row that survives is the last line seen before the game started.
"""
import csv
from pathlib import Path

COLS = ['league', 'game_date_et', 'start_utc', 'espn_event_id', 'away', 'home', 'team', 'espn_athlete_id', 'player',
        'market', 'line', 'over_odds', 'under_odds', 'source', 'captured_utc']


class Lines:
    def __init__(self, path):
        self.path = Path(path)
        self.rows = {}
        if self.path.exists():
            for r in csv.DictReader(open(self.path, encoding='utf-8', newline='')):
                self.rows[self.key(r)] = r
        self._idx = None

    @staticmethod
    def key(r):
        return (r['game_date_et'], r['espn_athlete_id'], r['market'])

    def index(self):
        if self._idx is None:
            self._idx = {}
            for r in self.rows.values():
                self._idx.setdefault((r['espn_athlete_id'], r['market']), {})[r['game_date_et']] = r
        return self._idx

    def line(self, aid, market, date):
        r = self.index().get((str(aid), market), {}).get(date)
        return float(r['line']) if r and r['line'] not in ('', None) else None

    def upsert(self, r):
        r = {c: '' if r.get(c) is None else str(r.get(c)) for c in COLS}
        self.rows[self.key(r)] = r
        self._idx = None

    def dates(self):
        return sorted({r['game_date_et'] for r in self.rows.values()})

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        rows = sorted(self.rows.values(), key=lambda r: (r['game_date_et'], r['espn_event_id'], r['player'], r['market']))
        tmp = self.path.with_suffix('.tmp')
        with open(tmp, 'w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, fieldnames=COLS, lineterminator='\n')
            w.writeheader()
            w.writerows(rows)
        tmp.replace(self.path)
