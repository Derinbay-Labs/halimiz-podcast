"""Ad figures and stop rules for the panel and the weekly report (#102).

metrics.json "ads_daily" holds one row per day and campaign, read from Google Ads by the
metrics routine: {date, campaign, spend, impressions, views, clicks, subscribers,
p25, p50, p75, p100}. The p* fields are play rates as fractions (0.42 = 42%): the share of
impressions that watched 25/50/75/100% of the video. budget.json gives each budget item its
"stop_rules". panel/index.html repeats figures() in JavaScript; keep the two in step.

Definitions
- cost per view = spend / views
- cost per subscriber = spend / earned subscribers; spend above the limit with no
  subscriber at all counts as crossed. When no row has a subscriber count (null: the
  channel is not linked to Google Ads), it is no data and the rule is skipped
- average watch = mean of the four play rates, each weighted by impressions across the
  days. It is the lower bound of the average share of the video watched.

Usage: python tools/ads_rules.py panel/data/metrics.json panel/data/budget.json FROM TO
Prints, per campaign, the figures for FROM..TO (inclusive, YYYY-MM-DD) and since the start,
and the rules each period crossed, as JSON.
"""
import json
import sys
from pathlib import Path

RATES = ("p25", "p50", "p75", "p100")
SUMS = ("spend", "impressions", "views", "clicks", "subscribers")


def figures(rows):
    """Sum a campaign's daily rows and derive cost per view, cost per subscriber and watch."""
    total = {k: sum(r.get(k) or 0 for r in rows) for k in SUMS}
    if not any(r.get("subscribers") is not None for r in rows):
        total["subscribers"] = None  # not read (channel not linked): no data, not zero
    rated = [r for r in rows if r.get("impressions") and all(r.get(p) is not None for p in RATES)]
    weight = sum(r["impressions"] for r in rated)
    for p in RATES:
        total[p] = sum(r[p] * r["impressions"] for r in rated) / weight if weight else None
    spend, views, subs = total["spend"], total["views"], total["subscribers"]
    total["cost_per_view"] = spend / views if views else None
    total["cost_per_subscriber"] = spend / subs if subs else None
    total["avg_watch"] = sum(total[p] for p in RATES) / len(RATES) if weight else None
    return total


def crossed(f, rules):
    """Return the crossed rules: "stop_cost_per_subscriber", "stop_avg_watch", "cpv_over_target"."""
    out = []
    limit = rules.get("max_cost_per_subscriber")
    if limit is not None and f["subscribers"] is not None and f["spend"] > limit and (f["subscribers"] == 0 or f["cost_per_subscriber"] > limit):
        out.append("stop_cost_per_subscriber")
    floor = rules.get("min_avg_watch")
    if floor is not None and f["avg_watch"] is not None and f["avg_watch"] < floor:
        out.append("stop_avg_watch")
    target = rules.get("cost_per_view_target")
    if target is not None and f["cost_per_view"] is not None and f["cost_per_view"] > target:
        out.append("cpv_over_target")
    return out


def rules_for(campaign, ads, budget):
    """The stop rules of the budget item a campaign belongs to; {} when it has none."""
    item = next((a.get("budget_item") for a in ads if a.get("campaign") == campaign), None) or campaign
    return next((i.get("stop_rules") or {} for i in budget.get("items", []) if i.get("name") == item), {})


def report(metrics, budget, start, end):
    daily = metrics.get("ads_daily") or []
    ads = metrics.get("ads") or []
    out = []
    for campaign in sorted({r["campaign"] for r in daily}):
        rows = [r for r in daily if r["campaign"] == campaign and r["date"] <= end]
        rules = rules_for(campaign, ads, budget)
        week = figures([r for r in rows if r["date"] >= start])
        total = figures(rows)
        out.append({"campaign": campaign, "rules": rules,
                    "period": {**week, "crossed": crossed(week, rules)},
                    "to_date": {**total, "crossed": crossed(total, rules)}})
    return out


def main(metrics, budget, start, end):
    m = json.loads(Path(metrics).read_text(encoding="utf-8"))
    b = json.loads(Path(budget).read_text(encoding="utf-8"))
    print(json.dumps(report(m, b, start, end), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:5])
