import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import ads_rules  # noqa: E402

RULES = {"cost_per_view_target": 0.40, "max_cost_per_subscriber": 25, "min_avg_watch": 0.30}


def row(date, spend=100, impressions=1000, views=300, subscribers=5, rates=(0.6, 0.4, 0.3, 0.2), campaign="YT"):
    return {"date": date, "campaign": campaign, "spend": spend, "impressions": impressions, "views": views,
            "clicks": 10, "subscribers": subscribers, **dict(zip(ads_rules.RATES, rates))}


class Figures(unittest.TestCase):
    def test_costs_and_watch(self):
        f = ads_rules.figures([row("2026-12-22")])
        self.assertAlmostEqual(f["cost_per_view"], 100 / 300)
        self.assertEqual(f["cost_per_subscriber"], 20)
        self.assertAlmostEqual(f["avg_watch"], 0.375)

    def test_rates_weighted_by_impressions_not_averaged_by_day(self):
        f = ads_rules.figures([row("2026-12-22", impressions=900, rates=(0.4,) * 4),
                               row("2026-12-23", impressions=100, rates=(0.0,) * 4)])
        self.assertAlmostEqual(f["avg_watch"], 0.36)

    def test_no_data(self):
        f = ads_rules.figures([])
        self.assertEqual((f["spend"], f["cost_per_view"], f["cost_per_subscriber"], f["avg_watch"]), (0, None, None, None))

    def test_row_without_rates_is_left_out_of_watch(self):
        f = ads_rules.figures([row("2026-12-22", rates=(None,) * 4), row("2026-12-23", rates=(0.5,) * 4)])
        self.assertAlmostEqual(f["avg_watch"], 0.5)
        self.assertEqual(f["spend"], 200)


class Crossed(unittest.TestCase):
    def test_within_rules(self):
        f = ads_rules.figures([row("2026-12-22", spend=100, views=300, subscribers=5)])
        self.assertEqual(ads_rules.crossed(f, RULES), [])

    def test_cost_per_subscriber(self):
        f = ads_rules.figures([row("2026-12-22", spend=130, views=400, subscribers=5)])
        self.assertEqual(ads_rules.crossed(f, RULES), ["stop_cost_per_subscriber"])

    def test_spend_over_limit_with_no_subscriber_is_crossed(self):
        f = ads_rules.figures([row("2026-12-22", spend=26, views=100, subscribers=0)])
        self.assertIn("stop_cost_per_subscriber", ads_rules.crossed(f, RULES))

    def test_unknown_subscribers_are_no_data_not_zero(self):
        f = ads_rules.figures([row("2026-12-22", spend=30, views=100, subscribers=None)])
        self.assertIsNone(f["subscribers"])
        self.assertIsNone(f["cost_per_subscriber"])
        self.assertEqual(ads_rules.crossed(f, RULES), [])

    def test_small_spend_with_no_subscriber_is_not_yet_crossed(self):
        f = ads_rules.figures([row("2026-12-22", spend=10, views=100, subscribers=0)])
        self.assertEqual(ads_rules.crossed(f, RULES), [])

    def test_watch_and_cpv(self):
        f = ads_rules.figures([row("2026-12-22", spend=100, views=200, subscribers=10, rates=(0.4, 0.3, 0.2, 0.1))])
        self.assertEqual(ads_rules.crossed(f, RULES), ["stop_avg_watch", "cpv_over_target"])


class Report(unittest.TestCase):
    def test_period_and_rules_from_budget(self):
        metrics = {"ads": [{"campaign": "YT", "budget_item": "YouTube in-feed + Shorts"}],
                   "ads_daily": [row("2026-12-21", subscribers=0, spend=30), row("2026-12-22"), row("2026-12-29")]}
        budget = {"items": [{"name": "YouTube in-feed + Shorts", "stop_rules": RULES}]}
        [r] = ads_rules.report(metrics, budget, "2026-12-22", "2026-12-28")
        self.assertEqual(r["period"]["spend"], 100)
        self.assertEqual(r["to_date"]["spend"], 130)
        self.assertEqual(r["rules"], RULES)
        self.assertEqual(r["period"]["crossed"], [])
        self.assertEqual(r["to_date"]["crossed"], ["stop_cost_per_subscriber"])

    def test_repo_files_parse(self):
        metrics = json.loads((ROOT / "panel/data/metrics.json").read_text(encoding="utf-8"))
        budget = json.loads((ROOT / "panel/data/budget.json").read_text(encoding="utf-8"))
        self.assertIsInstance(ads_rules.report(metrics, budget, "2026-12-22", "2026-12-28"), list)
        yt = next(i for i in budget["items"] if i["platform"] == "Google Ads")
        self.assertEqual(set(yt["stop_rules"]), set(RULES))


if __name__ == "__main__":
    unittest.main()
