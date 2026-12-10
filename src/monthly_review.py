"""Challenge the monthly decisions with raw-row comparisons and leave-one-month-out checks."""

import argparse
from fractions import Fraction
from pathlib import Path

from .diagnose import INCONCLUSIVE, INSUFFICIENT, NO_ESCALATION, REVIEW_SIGNAL, format_pct, optional_rate
from .io_utils import write_json
from .monthly_core import independent_cohorts
from .monthly_decisions import (
    PRIORITY, QUALITY, RECURRENT, TEMPORARY, matched_months, verify_decisions,
)
from .monthly_scope import read_monthly_scope
from .monthly_source import verify_snapshot


def raw_state(a: dict, b: dict, policy: dict, decline: int, minimum: int) -> str:
    if a["mature"] and b["mature"]:
        unknown_before = Fraction(a["unknown"], a["mature"])
        unknown_after = Fraction(b["unknown"], b["mature"])
        maximum = Fraction(policy["maximum_unknown_pct"], 100)
        gap = Fraction(policy["maximum_unknown_gap_pp"], 100)
        if max(unknown_before, unknown_after) > maximum or abs(unknown_after - unknown_before) > gap:
            return QUALITY
    if a["known"] < minimum or b["known"] < minimum:
        return INSUFFICIENT
    low = Fraction(b["timely"], b["mature"]) - Fraction(a["timely"] + a["unknown"], a["mature"])
    high = Fraction(b["timely"] + b["unknown"], b["mature"]) - Fraction(a["timely"], a["mature"])
    boundary = -Fraction(decline, 100)
    if high <= boundary:
        return REVIEW_SIGNAL
    if low > boundary:
        return NO_ESCALATION
    return INCONCLUSIVE


def raw_series(pairs: dict, month_states: dict, policy: dict) -> str:
    supported = [month for month, state in month_states.items() if state == REVIEW_SIGNAL]
    if supported:
        quarters = {1 + (month - 1) // 3 for month in supported}
        if len(supported) < policy["recurrent_months"] or len(quarters) < policy["recurrent_quarters"]:
            return TEMPORARY
        late_deltas = [b["known_not_timely"] - a["known_not_timely"] for month, (a, b) in pairs.items() if month in supported]
        if (sum(delta > 0 for delta in late_deltas) >= policy["minimum_late_increases_for_priority"]
                and sum(late_deltas) >= policy["minimum_net_additional_late_for_priority"]):
            return PRIORITY
        return RECURRENT
    active = set(month_states.values())
    if QUALITY in active:
        return QUALITY
    if active in ({INSUFFICIENT}, {NO_ESCALATION}):
        return active.pop()
    return INCONCLUSIVE


def leave_one_out(lookup: dict, name: str, years: tuple, months: list[int], days: int) -> dict:
    withheld = []
    for removed in months:
        aggregation = []
        for year in years:
            selected = [lookup[f"{year}-{month:02d}", name, days] for month in months if month != removed]
            aggregation.append(optional_rate(sum(row["timely"] for row in selected), sum(row["known"] for row in selected)))
        if all(rate is not None for rate in aggregation):
            withheld.append((removed, aggregation[1] - aggregation[0]))
    return {
        "complaint_type": name, "window_days": days, "tested_omissions": len(withheld),
        "minimum_delta_pp": format_pct(min((delta for _, delta in withheld), default=None)),
        "maximum_delta_pp": format_pct(max((delta for _, delta in withheld), default=None)),
        "omissions_with_decline": sum(delta < 0 for _, delta in withheld),
    }


def review(scope: dict, results: Path, manifest_path: Path, raw: Path) -> dict:
    decision, tables = verify_decisions(results, scope)
    _, pages, _ = verify_snapshot(scope, raw, manifest_path)
    controls, _ = independent_cohorts(pages, scope)
    years, months = matched_months(scope)
    policy = scope["policy"]
    raw_state_matches = 0
    for row in tables["window_pairs.csv"]:
        month, name, days = row["month"], row["complaint_type"], row["window_days"]
        before, after = [controls[f"{year}-{month:02d}", name, days] for year in years]
        a, b = (optional_rate(item["timely"], item["known"]) for item in (before, after))
        delta = format_pct(b - a if a is not None and b is not None else None)
        base_state = raw_state(before, after, policy, policy["decline_pp"], policy["minimum_known"])
        if (row["change_pp"] != delta or row["screen_state"] != base_state
                or row["known_late_change"] != after["known_not_timely"] - before["known_not_timely"]):
            raise ValueError("Independent raw-row review does not agree with the derived monthly comparison.")
        raw_state_matches += 1

    checks, omit = {}, []
    for name in sorted(scope["categories"]):
        pairs = {month: tuple(controls[f"{year}-{month:02d}", name, policy["primary_days"]] for year in years)
                 for month in months}
        states = {month: raw_state(a, b, policy, policy["decline_pp"], policy["minimum_known"])
                  for month, (a, b) in pairs.items()}
        baseline = raw_series(pairs, states, policy)
        if baseline != decision["categories"][name]["state"]:
            raise ValueError("The independent prioritization has a different category decision.")
        evidence = {}
        for decline, minimum in ((2, 50), (5, 1000)):
            variant = {month: raw_state(a, b, policy, decline, minimum) for month, (a, b) in pairs.items()}
            category = raw_series(pairs, variant, policy)
            actual = next(row for row in tables["threshold_sensitivity.csv"] if row["complaint_type"] == name
                          and row["decline_pp"] == decline and row["minimum_known"] == minimum
                          and row["recurrent_months_required"] == policy["recurrent_months"])
            supported = [month for month, value in variant.items() if value == REVIEW_SIGNAL]
            eligible = sum(value not in {QUALITY, INSUFFICIENT} for value in variant.values())
            if (category != actual["classification"] or " ".join(map(str, supported)) != actual["supported_months"]
                    or len(supported) != actual["supported_month_count"] or eligible != actual["eligible_month_count"]):
                raise ValueError("The alternative policy does not match the independent raw-row review.")
            evidence[f"{decline}_pp_{minimum}_known"] = {
                "state": category, "supported_months": supported, "eligible_months": eligible,
            }
        checks[name] = {"baseline_state": baseline, "alternate_policy": evidence}
        omit.extend(leave_one_out(controls, name, years, months, days) for days in scope["followup_days"])
    return {
        "analysis_version": scope["analysis_version"], "state": "PASS",
        "independent_month_pair_checks": raw_state_matches, "category_decisions": checks,
        "leave_one_month_out": omit,
        "independence": "Separate raw-row calculation and independent policy arithmetic. The publisher and source rows are shared.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", type=Path, default=Path("config/analysis.json"))
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--raw-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = review(read_monthly_scope(args.scope), args.results, args.manifest, args.raw_dir)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f"Independent monthly review held: {exc}\n")
    write_json(args.results / "independent_review.json", result)
    print(f'Independent quality challenge passed {result["independent_month_pair_checks"]} matched comparisons.')


if __name__ == "__main__":
    main()
