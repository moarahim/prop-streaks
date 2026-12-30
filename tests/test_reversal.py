"""Reversal Signal tests: python -m unittest discover tests   (no network, writes only to temp folders)"""
import csv
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from streaks import espn, grade, page as P, reversal as R, slate
from streaks.config import LEDGER
from streaks.lines import Lines


def sig(side, line, games, market='Points', league='nba', over='-110', under='-105', **k):
    return R.signal(league, market, line, side, len(games), games, over, under, **k)


class Qualification(unittest.TestCase):
    def test_example_card(self):
        s = sig('O', 20.5, [(19.5, 21), (19.5, 20), (19.5, 25), (19.5, 20)], under='-118')
        self.assertEqual((s['q'], s['t'], s['avg'], s['mv'], s['fl'], s['side'], s['price']), (1, 1, 19.5, 1.0, [1, 3], 'U', '-118'))

    def test_under_streak_recommends_over(self):
        s = sig('U', 18.5, [(19.5, 19), (20.5, 10), (18.5, 12)], over='+102')
        self.assertEqual((s['q'], s['t'], s['mv'], s['fl'], s['side'], s['price']), (1, 2, 1.0, [0], 'O', '+102'))

    def test_move_is_not_rounded(self):
        games = [(20.5, 21)] * 12 + [(21, 22)]          # 21.5 - 20.538... = 0.96, which rounds to 1.0
        s = sig('O', 21.5, games)
        self.assertEqual((s['q'], round(s['mv'], 1)), (0, 1.0))

    def test_move_must_be_toward_the_streak(self):
        self.assertEqual(sig('O', 18.5, [(20.5, 21)] * 4)['q'], 0)
        self.assertEqual(sig('U', 22.5, [(20.5, 19)] * 4)['q'], 0)

    def test_needs_a_flipped_game_and_a_push_is_not_one(self):
        self.assertEqual(sig('O', 20, [(18.5, 21), (18.5, 20), (18.5, 20)])['q'], 0)
        self.assertEqual(sig('O', 20, [(18.5, 21), (18.5, 20), (18.5, 19)])['fl'], [2])

    def test_length_and_tiers(self):
        g = (19.5, 20)
        self.assertEqual([(s['q'], s['t']) for s in (sig('O', 20.5, [g] * n) for n in (2, 3, 4, 8))], [(0, 0), (1, 2), (1, 1), (1, 1)])

    def test_markets_and_league(self):
        g = [(19.5, 20)] * 4
        self.assertEqual([sig('O', 20.5, g, market=m)['q'] for m in ('Points', 'Rebounds', 'Assists', 'PTS + REB', 'PTS + AST + REB')], [1, 1, 1, 0, 0])
        self.assertIsNone(sig('O', 20.5, g, league='nfl', market='Receptions'))

    def test_price_never_matters(self):
        g = [(19.5, 20)] * 4
        self.assertEqual([sig('O', 20.5, g, under=u)['q'] for u in ('-900', '+500', '')], [1, 1, 1])

    def test_incomplete_or_unverified_streak_gives_nothing(self):
        self.assertIsNone(R.signal('nba', 'Points', 20.5, 'O', 4, [(19.5, 20)] * 3))
        self.assertIsNone(sig('O', 20.5, [(19.5, 20), (None, 20), (19.5, 20)]))
        self.assertIsNone(sig('O', 20.5, [(19.5, 20), (19.5, 19), (19.5, 20)]))


class Records(unittest.TestCase):
    def row(self, verdict, price, tier=1, sample='backtest', q=1, league='nba', **k):
        return dict(league=league, date='20261215', verdict=verdict, filler='', reversal_qualified=q, reversal_tier=tier, recommended_price=price, reversal_sample=sample, **k)

    def test_prices_are_never_assumed(self):
        r = R.record([self.row('hit', '+150'), self.row('held', '-200'), self.row('hit', ''), self.row('held', ''), self.row('void', '-110'), self.row('push', '-110')])
        self.assertEqual((r['w'], r['l'], r['void'], r['push'], r['units'], r['roi']), (1, 1, 1, 1, 0.5, 25.0))
        self.assertEqual((r['noprice']['w'], r['noprice']['l']), (1, 1))

    def test_live_and_backtest_and_tiers_stay_apart(self):
        rs = R.records([self.row('hit', '-110'), self.row('hit', '-110', tier=2), self.row('held', '-110', sample='live'), self.row('hit', '-110', q=0),
                        self.row('pending', '-110'), self.row('hit', '-110', league='nfl')], 'nba')
        self.assertEqual({(s, t): R.wl(r) for s, x in rs.items() for t, r in x.items()},
                         {('backtest', 1): '1–0', ('backtest', 2): '1–0', ('backtest', 'all'): '2–0', ('live', 1): '0–1', ('live', 2): '0–0', ('live', 'all'): '0–1'})


class Pipeline(unittest.TestCase):
    """slate.build and grade.run on one made-up game, with ESPN and SharpAPI replaced."""
    DATE = '2027-01-05'
    PAST = [('g4', '2027-01-03', 19.5, 21), ('g3', '2027-01-01', 19.5, 20), ('g2', '2026-12-30', 19.5, 25), ('g1', '2026-12-28', 19.5, 20)]

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.state, self.result, self.line, self.under = 'pre', None, 20.5, '-118'
        self.lines = Lines(self.tmp / 'lines.csv')
        for _, d, ln, _ in self.PAST:
            self.lines.upsert({'game_date_et': d, 'espn_athlete_id': '7', 'market': 'Points', 'line': ln})
        ev = lambda: {'id': 'g5', 'start': '2027-01-06T00:00Z', 'state': self.state, 'away': 'BOS', 'home': 'NY', 'away_id': '1', 'home_id': '2',
                      'score': '100-99', 'neutral': False, 'seasontype': 2}
        log = lambda *a: {i: {'d': d, 's': {'points': str(r), 'minutes': '30'}, 'opp_id': '', 'opp': '', 'at': ''}
                          for i, d, r in [(i, d, r) for i, d, _, r in self.PAST] + ([('g5', self.DATE, self.result)] if self.result is not None else [])}
        prop = lambda *a: ([{'ev': ev(), 'aid': '7', 'name': 'Test Player', 'team_id': '1', 'pos': 'G', 'mkt': 'Points', 'line': self.line,
                             'over': '-104', 'under': self.under, 'updated': ''}] if self.state == 'pre' else [], {})
        for target, name, fn in ((espn, 'scoreboard', lambda *a: [ev()]), (espn, 'gamelog', log), (espn, 'injuries', lambda *a: ({}, {})),
                                 (espn, 'team_by_id', lambda *a: {'1': {'abbr': 'BOS'}, '2': {'abbr': 'NY'}}),
                                 (espn, 'schedule', lambda *a: [{'id': i, 'd': d, 'opp': 'MIA', 'opp_id': '3', 'home': True, 'neutral': False} for i, d, *_ in self.PAST]),
                                 (slate, 'props_from_sharp', prop)):
            p = mock.patch.object(target, name, fn)
            p.start()
            self.addCleanup(p.stop)
        for m, v in ((P, self.tmp),):
            p = mock.patch.object(m, 'DOCS', v)
            p.start()
            self.addCleanup(p.stop)
        self.ledger = self.tmp / 'ledger.csv'

    def build(self, prev=None):
        pg = slate.build('nba', self.DATE, self.lines, prev=prev)[0]
        P.write(pg, P.page_path('nba', self.DATE))
        return P.read(P.page_path('nba', self.DATE))

    def grade(self):
        grade.run('nba', self.DATE, ledger=self.ledger, picks_ledger=self.tmp / 'picks.csv')
        return list(csv.DictReader(open(self.ledger, encoding='utf-8')))

    KEY = 'Test Player|Points'

    def test_refresh_recalculates_then_start_freezes(self):
        a = self.build()
        self.assertEqual((a['signals'][self.KEY]['q'], a['signals'][self.KEY]['price'], a['signals'][self.KEY]['live']), (1, '-118', 1))
        self.line = 20.0
        b = self.build(a)
        self.assertEqual((b['signals'][self.KEY]['q'], b['signals'][self.KEY]['mv']), (0, 0.5))
        self.line, self.under = 21.5, '-130'
        c = self.build(b)
        self.assertEqual((c['signals'][self.KEY]['q'], c['signals'][self.KEY]['price']), (1, '-130'))
        self.state, self.line, self.under, self.result = 'in', 5.5, '+900', 3
        d = self.build(c)
        self.state = 'post'
        e = self.build(d)
        for pg in (d, e):
            self.assertEqual((pg['signals'], pg['fd'], pg['props']), (c['signals'], c['fd'], c['props']))

    def test_result_never_changes_the_signal_and_regrading_does_not_double_count(self):
        before = self.build()['signals']
        self.state, seen = 'post', []
        for self.result in (5, 50, 5):
            rows = self.grade()
            self.assertEqual(len(rows), 1)
            seen.append(({c: rows[0][c] for c in R.COLS}, rows[0]['verdict']))
            self.assertEqual(P.read(P.page_path('nba', self.DATE, graded=True))['signals'], before)
        self.assertEqual([v for _, v in seen], ['hit', 'held', 'hit'])
        self.assertEqual(seen[0][0], seen[1][0])
        self.assertEqual(seen[0][0], {'reversal_qualified': '1', 'reversal_tier': '1', 'streak_average_line': '19.5', 'directional_line_move': '1.0', 'flipped_games_count': '2',
                                      'flipped_games_percentage': '50.0', 'recommended_side': 'Under', 'recommended_price': '-118', 'reversal_sample': 'live'})
        self.assertEqual(R.wl(R.records(rows, 'nba')['live'][1]), '1–0')

    def test_page_from_before_the_signal_grades_as_backtest(self):
        pg = self.build()
        del pg['signals']
        P.write(pg, P.page_path('nba', self.DATE))
        self.state, self.result = 'post', 5
        self.assertEqual({k: v for k, v in self.grade()[0].items() if k in ('reversal_qualified', 'reversal_sample')}, {'reversal_qualified': '1', 'reversal_sample': 'backtest'})


class December(unittest.TestCase):
    """The Dec 2-29, 2026 archive, worked out again from the pregame pages in docs/."""
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.addClassCleanup(shutil.rmtree, cls.tmp)
        cls.committed = [x for x in csv.DictReader(open(LEDGER, encoding='utf-8')) if '20261202' <= x['date'] <= '20261229']
        f = cls.tmp / 'ledger.csv'
        cols = [c for c in cls.committed[0] if c not in R.COLS]
        with open(f, 'w', newline='', encoding='utf-8') as fh:
            w = csv.DictWriter(fh, fieldnames=cols, extrasaction='ignore')
            w.writeheader()
            w.writerows(cls.committed)
        with mock.patch.object(R, '_history', lambda *a: {}):     # pages only, no ESPN
            R.backfill(f)
        cls.rows = list(csv.DictReader(open(f, encoding='utf-8')))

    def test_expected_record(self):
        rs = R.records(self.rows, 'nba')['backtest']
        got = {t: (r['w'], r['l'], round(r['units'], 2), round(r['roi'], 1), r['noprice']['n']) for t, r in rs.items()}
        self.assertEqual(got, {1: (46, 17, 19.09, 30.3, 0), 2: (23, 6, 12.48, 43.0, 0), 'all': (69, 23, 31.57, 34.3, 0)})

    def test_same_as_the_committed_ledger(self):
        for a, b in zip(self.rows, self.committed):
            if a['reversal_sample']:
                self.assertEqual({c: a[c] for c in R.COLS}, {c: b.get(c) for c in R.COLS}, (a['date'], a['player'], a['market']))

    def test_nfl_untouched(self):
        self.assertFalse(any(x[c] for x in self.rows if x['league'] == 'nfl' for c in R.COLS))


if __name__ == '__main__':
    unittest.main()
