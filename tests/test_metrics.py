"""Reproduce the worked examples in Good Stocks Cheap with metrics.py.

Run:  python3 -m unittest discover -s tests -v      (no third-party packages needed)
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import metrics as M  # noqa: E402

MIL = 1_000_000


class GapCaseStudy(unittest.TestCase):
    """Ch. 7-11 case study: The Gap, Inc., fiscal 2015."""

    # Ch. 7: lease schedule 2016-2020 from the 10-K, 2021-2032 allocated by the author
    LEASES = [1135, 1098, 946, 821, 682, 500, 400, 300, 200] + [89.75] * 8

    def test_capitalized_leases_present_value(self):
        pv = M.present_value([x * MIL for x in self.LEASES], 0.04)
        self.assertAlmostEqual(pv, 5_693_244_523, delta=1)

    def test_capital_employed(self):
        nibcl = (1112 + 230 + 23) * MIL  # payables, accrued comp, taxes payable
        with_cash = M.capital_employed(7473 * MIL, nibcl, 1370 * MIL, subtract_cash=False)
        without = M.capital_employed(7473 * MIL, nibcl, 1370 * MIL, subtract_cash=True)
        self.assertEqual(with_cash, 6108 * MIL)
        self.assertEqual(without, 4738 * MIL)
        pv = M.present_value([x * MIL for x in self.LEASES], 0.04)
        self.assertAlmostEqual(M.capital_employed(7473 * MIL, nibcl, 1370 * MIL, capitalized_leases=pv,
                                                  subtract_cash=False), 11_801_244_523, delta=1)

    def test_operating_income_with_leases(self):
        pv = 5_693_244_523
        oi = M.lease_adjusted_operating_income(1524 * MIL, 1313 * MIL, pv, 0.04)
        self.assertAlmostEqual(oi, 1_751_729_781, delta=1)

    def test_levered_free_cash_flow(self):
        interest = 5_693_244_523 * 0.04
        fcf = M.levered_free_cash_flow(1594 * MIL, 726 * MIL, 1313 * MIL, interest)
        self.assertAlmostEqual(fcf, 1_953_270_219, delta=1)

    def test_book_values_and_leverage(self):
        self.assertEqual(M.tangible_book_value(2545 * MIL, 277 * MIL), 2268 * MIL)
        self.assertAlmostEqual(M.liabilities_to_equity(4928 * MIL, 2545 * MIL), 1.94, places=2)


class FlowserveCaseStudy(unittest.TestCase):
    """Ch. 14 case study: Flowserve Corporation at $45.50."""
    SHARES = 129_781_000
    MCAP = 45.50 * SHARES

    def test_market_cap(self):
        self.assertAlmostEqual(self.MCAP, 5_905_035_500, delta=1)

    def test_leases_and_fcf(self):
        sched = [45.505, 37.553, 28.355, 22.063, 18.699, 15, 12, 10, 8, 6, 5, 4, 3.848]
        pv = M.present_value([x * MIL for x in sched], 0.02)
        self.assertAlmostEqual(pv, 198_813_374, delta=2)
        fcf = M.levered_free_cash_flow(417.092 * MIL, 181.861 * MIL, 53.1 * MIL, pv * 0.02)
        self.assertAlmostEqual(fcf, 284_354_733, delta=2)
        mcap_fcf = self.MCAP / fcf
        self.assertEqual(round(mcap_fcf), 21)
        self.assertEqual(round(self.MCAP / (fcf + 45 * MIL)), 18)

    def test_enterprise_value_and_ev_oi(self):
        ev_low = M.enterprise_value(self.MCAP, 0, 18.321 * MIL, (62.566 + 1573.45) * MIL,
                                    310.318 * MIL, subtract_cash=True)
        ev_high = M.enterprise_value(self.MCAP, 0, 18.321 * MIL, (62.566 + 1573.45) * MIL,
                                     310.318 * MIL, subtract_cash=False)
        self.assertAlmostEqual(ev_low, 7_249_054_500, delta=1)
        self.assertAlmostEqual(ev_high, 7_559_372_500, delta=1)
        oi = M.lease_adjusted_operating_income(525.568 * MIL, 53.1 * MIL, 198_813_374, 0.02)
        self.assertAlmostEqual(oi, 529_544_267, delta=2)
        self.assertEqual(round(ev_low / oi), 14)
        self.assertEqual(round(ev_high / oi), 14)

    def test_book_multiples(self):
        self.assertEqual(round(self.MCAP / (1722.665 * MIL)), 3)
        tbv = M.tangible_book_value(1722.665 * MIL, (1240.187 + 228.294) * MIL)
        self.assertAlmostEqual(tbv, 254.184 * MIL, delta=1)
        self.assertEqual(round(self.MCAP / tbv), 23)

    def test_limit_price(self):
        # Book: "It shows that Flowserve is inexpensive at $17 a share."
        other_claims_cash_sub = (18.321 + 62.566 + 1573.45 - 310.318) * MIL
        lp = M.limit_price(self.SHARES, 284_354_733, 529_544_267, other_claims_cash_sub, 8, 7)
        self.assertEqual(int(lp), 17)

    def test_backvalued_2014(self):
        fcf_2014 = M.levered_free_cash_flow(570.962 * MIL, 120 * MIL, 56.2 * MIL, 7_420_264)
        self.assertAlmostEqual(fcf_2014, 499_741_736, delta=1)
        self.assertEqual(round(self.MCAP / fcf_2014), 12)


class GrowthMath(unittest.TestCase):
    def test_book_examples(self):
        self.assertAlmostEqual(M.growth(3, 4), 1 / 3)                     # Ch. 11 $3 -> $4
        # The book's procedure: add 100% to each year, GEOMEAN, subtract 100%.
        # (Its printed 14% / 10.3% examples apply GEOMEAN to the raw percentage
        # figures; the add-100% procedure gives true compound growth.)
        self.assertAlmostEqual(M.geometric_mean_growth([0.12, 0.11, 0.22]), 0.1490, places=3)
        self.assertAlmostEqual(M.geometric_mean_growth([-0.10, 0.10]), (0.9 * 1.1) ** 0.5 - 1)
        self.assertIsNone(M.geometric_mean_growth([0.1, -1.0]))
        self.assertIsNone(M.growth(-5, 3))                                # undefined base

    def test_four_versions(self):
        r = M.four_return_versions([10, 12, 14], [100, 100, 100], [80, 80, 80])
        self.assertAlmostEqual(r["end_with_cash"], 36 / 300)
        self.assertAlmostEqual(r["begin_with_cash"], 26 / 200)
        self.assertAlmostEqual(r["end_without_cash"], 36 / 240)
        self.assertAlmostEqual(r["begin_without_cash"], 26 / 160)


class EvaluateVerdicts(unittest.TestCase):
    def _years(self, oi_growth=0.10, oi0=200.0):
        ys = []
        for i in range(4):
            oi = oi0 * (1 + oi_growth) ** i
            ys.append(M.YearData(period=f"202{i}-12-31", operating_income=oi, cfo=oi * 0.9,
                                 capex=oi * 0.2, total_assets=1000, cash=100, nibcl=150,
                                 goodwill=50, intangibles=80, total_liabilities=500,
                                 book_value=500, diluted_shares=100, net_income=oi * 0.7))
        return ys

    def test_good_and_cheap(self):
        ys = self._years()
        oi, fcf = ys[-1].operating_income, ys[-1].cfo - ys[-1].capex
        snap = M.Snapshot(market_cap=5 * fcf, shares_outstanding=100, price=5 * fcf / 100,
                          debt=200, cash=100, book_value=500, intangibles=80, total_liabilities=500)
        e = M.evaluate(ys, snap)
        self.assertEqual(e.verdict, "BUY CANDIDATE", e.failed())

    def test_good_but_expensive(self):
        ys = self._years()
        snap = M.Snapshot(market_cap=20_000, shares_outstanding=100, price=200, debt=200, cash=100,
                          book_value=500, intangibles=80, total_liabilities=500)
        e = M.evaluate(ys, snap)
        self.assertEqual(e.verdict, "WATCHLIST")
        self.assertIsNotNone(e.metrics["limit_price"])
        self.assertLess(e.metrics["limit_price"], 200)

    def test_shrinking_business_rejected(self):
        ys = self._years(oi_growth=-0.05)
        snap = M.Snapshot(market_cap=500, shares_outstanding=100, price=5, debt=0, cash=0,
                          book_value=500, intangibles=80, total_liabilities=500)
        self.assertEqual(M.evaluate(ys, snap).verdict, "NOT GOOD")

    def test_low_roce_rejected(self):
        ys = self._years(oi0=50)
        snap = M.Snapshot(market_cap=100, shares_outstanding=100, price=1, debt=0, cash=0,
                          book_value=500, intangibles=80, total_liabilities=500)
        e = M.evaluate(ys, snap)
        self.assertEqual(e.verdict, "NOT GOOD")
        self.assertIn("ROCE (worst of 4)", e.failed())

    def test_too_few_years(self):
        e = M.evaluate(self._years()[:2], M.Snapshot())
        self.assertEqual(e.verdict, "INSUFFICIENT DATA")


if __name__ == "__main__":
    unittest.main()
