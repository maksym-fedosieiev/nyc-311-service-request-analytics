"""Derive all monthly comparisons and decisions from reconciled cohort evidence."""

import argparse
from collections import Counter
import csv
from fractions import Fraction
import json
from pathlib import Path

from .diagnose import (
    DATA_FAILURE, INCONCLUSIVE, INSUFFICIENT, NO_ESCALATION, REVIEW_SIGNAL,
    DataQualityFailure, difference, format_pct, group_state, optional_rate, table,
)
from .io_utils import write_csv, write_json
from .monthly_diagnostics import nearest
from .monthly_run import CORE_FILES, cohort_contract, hashes
from .monthly_scope import periods, read_monthly_scope
from .scope_identity import fingerprint


QUALITY = "comparison_quality_issue"
TEMPORARY = "potential_short_lived_deviation"
RECURRENT = "recurrent_review_signal"
PRIORITY = "priority_admin_process_review"
ACTION = {
    DATA_FAILURE: "hold_decision", QUALITY: "check_recording_and_comparability",
    INSUFFICIENT: "collect_comparable_evidence", INCONCLUSIVE: "clarify_uncertainty",
    NO_ESCALATION: "continue_monitoring", TEMPORARY: "verify_isolated_month_and_monitor",
    RECURRENT: "check_recording_and_repeatability", PRIORITY: "inspect_admin_closure_process",
}


def load_core(directory: Path, scope: dict) -> tuple[dict, dict]:
    try:
        proof = json.loads((directory / "analysis_assurance.json").read_text(encoding="utf-8"))
        if (proof["state"] != "PASS" or proof["analysis_version"] != scope["analysis_version"]
                or proof["cohort_scope_sha256"] != cohort_contract(scope)):
            raise DataQualityFailure("The approved cohort has no passing analysis assurance.")
        if proof["checked_output_sha256"] != hashes(directory, CORE_FILES):
            raise DataQualityFailure("A required reconciled analytical artifact changed.")
        cohort = table(directory / "cohort_windows.csv")
        control = table(directory / "cohort_reconciliation.csv")
        publisher = table(directory / "publisher_reconciliation.csv")
        if (len(cohort) != len(control) or len(cohort) != proof["cohort_cells"]
                or len(publisher) != proof["publisher_group_controls"]
                or any(row["state"] != "PASS" for row in control)
                or any(int(row["residual"]) for row in publisher)):
            raise DataQualityFailure("Reconciliation totals or status do not support this decision.")
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as exc:
        raise DataQualityFailure(str(exc)) from exc
    return proof, {
        "cohorts": cohort, "intake": table(directory / "intake_months.csv"),
        "clock": table(directory / "clock_concentration.csv"),
    }


def matched_months(scope: dict) -> tuple[tuple[int, int], list[int]]:
    groups = {}
    for period in periods(scope):
        groups.setdefault(period.start.year, set()).add(period.start.month)
    years = tuple(sorted(groups))
    if len(years) != 2 or groups[years[0]] != groups[years[1]]:
        raise ValueError("Matched decisions require two years with the same predeclared calendar months.")
    return years, sorted(groups[years[0]])


def read_window(rows: list[dict]) -> dict:
    lookup = {}
    for row in rows:
        key = (row["intake_month"], row["complaint_type"], int(row["window_days"]))
        if key in lookup:
            raise DataQualityFailure("Duplicate month/category/window in checked results.")
        lookup[key] = {name: int(row[name]) for name in
                       ("mature", "known", "unknown", "timely", "known_not_timely", "source_rows")}
    return lookup


def comparison(older: dict, later: dict) -> dict:
    r0 = optional_rate(older["timely"], older["known"])
    r1 = optional_rate(later["timely"], later["known"])
    minimum = difference(optional_rate(later["timely"], later["mature"]),
                         optional_rate(older["timely"] + older["unknown"], older["mature"]))
    maximum = difference(optional_rate(later["timely"] + later["unknown"], later["mature"]),
                         optional_rate(older["timely"], older["mature"]))
    return {"prior": older, "current": later, "prior_rate": r0, "current_rate": r1,
            "low_delta": minimum, "high_delta": maximum, "delta": difference(r1, r0),
            "minimum_known": min(older["known"], later["known"]),
            "late_change": later["known_not_timely"] - older["known_not_timely"]}


def month_screen(pair: dict, policy: dict, decline: int, minimum: int) -> str:
    older, later = pair["prior"], pair["current"]
    previous = optional_rate(older["unknown"], older["mature"])
    current = optional_rate(later["unknown"], later["mature"])
    if ((previous is not None and previous > policy["maximum_unknown_pct"])
            or (current is not None and current > policy["maximum_unknown_pct"])
            or (previous is not None and current is not None
                and abs(current - previous) > policy["maximum_unknown_gap_pp"])):
        return QUALITY
    return group_state(pair["minimum_known"] >= minimum, pair["low_delta"], pair["high_delta"], decline)


def classify_series(states: dict[int, str], pairs: dict[int, dict], policy: dict, recurrence: int) -> dict:
    flagged = [month for month, state in states.items() if state == REVIEW_SIGNAL]
    quarters = sorted({(month - 1) // 3 + 1 for month in flagged})
    increases = sum(pairs[month]["late_change"] > 0 for month in flagged)
    net_late = sum(pairs[month]["late_change"] for month in flagged)
    recurring = len(flagged) >= recurrence and len(quarters) >= policy["recurrent_quarters"]
    if recurring:
        if (increases >= policy["minimum_late_increases_for_priority"]
                and net_late >= policy["minimum_net_additional_late_for_priority"]):
            state = PRIORITY
        else:
            state = RECURRENT
    elif flagged:
        state = TEMPORARY
    elif QUALITY in states.values():
        state = QUALITY
    elif all(item == INSUFFICIENT for item in states.values()):
        state = INSUFFICIENT
    elif all(item == NO_ESCALATION for item in states.values()):
        state = NO_ESCALATION
    else:
        state = INCONCLUSIVE
    frequencies = Counter(states.values())
    return {
        "state": state, "action": ACTION[state], "flagged_months": flagged,
        "distinct_supported_quarters": quarters, "positive_late_change_months": increases,
        "net_additional_known_late_in_supported_months": net_late,
        "month_states": dict(states), "month_state_counts": dict(frequencies),
    }


def rendered_comparison(pair: dict, header: dict, state: str) -> dict:
    row = dict(header)
    for prefix, side in (("prior", "prior"), ("current", "current")):
        data = pair[side]
        row.update({f"{prefix}_{field}": data[field] for field in
                    ("known", "timely", "unknown", "known_not_timely")})
    return {**row, "prior_rate_pct": format_pct(pair["prior_rate"]),
            "current_rate_pct": format_pct(pair["current_rate"]), "change_pp": format_pct(pair["delta"]),
            "unknown_bounds_change_low_pp": format_pct(pair["low_delta"]),
            "unknown_bounds_change_high_pp": format_pct(pair["high_delta"]),
            "known_late_change": pair["late_change"], "screen_state": state}


def window_tables(lookup: dict, scope: dict, years: tuple, months: list[int]) -> tuple[dict, dict]:
    policy = scope["policy"]
    initial = policy["primary_days"]
    pairs = {}
    rows = []
    for name in sorted(scope["categories"]):
        for month in months:
            for days in scope["followup_days"]:
                old, new = [lookup[f"{year}-{month:02d}", name, days] for year in years]
                pair = comparison(old, new)
                pairs[name, month, days] = pair
                state = month_screen(pair, policy, policy["decline_pp"], policy["minimum_known"])
                rows.append(rendered_comparison(pair, {"complaint_type": name, "month": month, "window_days": days},
                                                state))
    priority_rows, sensitivity, category_results = [], [], {}
    for name in sorted(scope["categories"]):
        primary = {month: pairs[name, month, initial] for month in months}
        reference = {month: month_screen(pair, policy, policy["decline_pp"], policy["minimum_known"])
                     for month, pair in primary.items()}
        main = classify_series(reference, primary, policy, policy["recurrent_months"])
        category_results[name] = main
        for month, state in reference.items():
            if state == REVIEW_SIGNAL:
                state = main["state"]
            priority_rows.append({
                "complaint_type": name, "month": month, "classification": state, "action": ACTION[state],
                "known_late_change": primary[month]["late_change"], "series_classification": main["state"],
            })
        for decline in sorted({policy["decline_pp"], *policy["alternative_decline_pp"]}):
            for minimum in sorted({policy["minimum_known"], *policy["alternative_minimum_known"]}):
                states = {month: month_screen(pair, policy, decline, minimum) for month, pair in primary.items()}
                for recurrence in sorted({policy["recurrent_months"], *policy["alternative_recurrent_months"]}):
                    outcome = classify_series(states, primary, policy, recurrence)
                    sensitivity.append({
                        "complaint_type": name, "decline_pp": decline, "minimum_known": minimum,
                        "recurrent_months_required": recurrence, "classification": outcome["state"],
                        "supported_months": " ".join(str(month) for month in outcome["flagged_months"]),
                        "supported_month_count": len(outcome["flagged_months"]),
                        "eligible_month_count": sum(item not in {INSUFFICIENT, QUALITY} for item in states.values()),
                    })
    return {"window_pairs.csv": rows, "monthly_priorities.csv": priority_rows,
            "threshold_sensitivity.csv": sensitivity}, category_results


def aggregate_cells(cells: list[dict]) -> dict:
    return {field: sum(cell[field] for cell in cells) for field in
            ("mature", "known", "unknown", "timely", "known_not_timely", "source_rows")}


def intake_tables(lookup: dict, intake: list[dict], scope: dict, years: tuple, months: list[int]) -> tuple[list, list, list]:
    categories = sorted(scope["categories"])
    indexed = {(int(row["year"]), int(row["month"]), row["complaint_type"]): row for row in intake}
    paired_intake, annual, mix = [], [], []
    names = [*categories, "All scoped categories"]
    for month in months:
        for name in names:
            selected = categories if name not in categories else [name]
            old, new = [sum(int(indexed[year, month, cat]["recorded_intake"]) for cat in selected) for year in years]
            days_before, days_after = [int(indexed[year, month, selected[0]]["calendar_days"]) for year in years]
            daily_before, daily_after = (Fraction(old, days_before), Fraction(new, days_after))
            paired_intake.append({
                "month": month, "complaint_type": name, "prior_count": old, "current_count": new, "count_change": new - old,
                "count_change_pct": format_pct(optional_rate(new - old, old)),
                "prior_days": days_before, "current_days": days_after,
                "prior_per_day": format_pct(daily_before), "current_per_day": format_pct(daily_after),
                "per_day_change_pct": format_pct((daily_after / daily_before - 1) * 100 if daily_before else None),
            })
    for year in years:
        total = sum(int(indexed[year, month, cat]["recorded_intake"]) for cat in categories for month in months)
        for name in names:
            selected = categories if name not in categories else [name]
            for days in scope["followup_days"]:
                cell = aggregate_cells([lookup[f"{year}-{month:02d}", cat, days] for cat in selected for month in months])
                annual.append({
                    "year": year, "complaint_type": name, "window_days": days,
                    "intake": cell["source_rows"], "intake_share_pct": format_pct(optional_rate(cell["source_rows"], total)),
                    "known": cell["known"], "unknown": cell["unknown"], "timely": cell["timely"],
                    "known_not_timely": cell["known_not_timely"],
                    "rate_pct": format_pct(optional_rate(cell["timely"], cell["known"])),
                })
    primary = scope["policy"]["primary_days"]
    for key, selected in [(str(month), [month]) for month in months] + [("All paired months", months)]:
        by_year = [[aggregate_cells([lookup[f"{year}-{month:02d}", name, primary] for month in selected])
                    for name in categories] for year in years]
        pooled = [aggregate_cells(group) for group in by_year]
        rates = [optional_rate(row["timely"], row["known"]) for row in pooled]
        delta = difference(rates[1], rates[0])
        within = composition = None
        if all(cell["known"] for group in by_year for cell in group):
            w0, w1 = [[Fraction(row["known"], all_rows["known"]) for row in group]
                      for group, all_rows in zip(by_year, pooled)]
            r0, r1 = [[optional_rate(row["timely"], row["known"]) for row in group] for group in by_year]
            within = sum((a + b) * (late - prior) / 2 for a, b, prior, late in zip(w0, w1, r0, r1))
            composition = sum((late + prior) * (b - a) / 2 for a, b, prior, late in zip(w0, w1, r0, r1))
            if within + composition != delta:
                raise ValueError("The midpoint decomposition does not close exactly.")
        mix.append({"month": key, "window_days": primary,
            "prior_pooled_rate_pct": format_pct(rates[0]), "current_pooled_rate_pct": format_pct(rates[1]),
            "delta_pp": format_pct(delta), "within_category_pp": format_pct(within),
            "composition_pp": format_pct(composition)})
    return paired_intake, annual, mix


def clock_screen(data: list[dict], scope: dict, years: tuple, months: list[int]) -> list[dict]:
    design = scope["clock_check"]
    indexed = {(int(row["year"]), int(row["month"]), row["complaint_type"]): row for row in data}
    result = []
    for name in sorted(scope["categories"]):
        baseline = sorted(
            optional_rate(int(row["peak_hour_count"]), int(row["recorded_closes"]))
            for (year, _, label), row in indexed.items() if year == years[0] and label == name
            and int(row["recorded_closes"]) >= design["minimum_observed_closures"]
        )
        p90 = nearest(baseline, .9)
        for month in months:
            prior, later = [indexed[year, month, name] for year in years]
            n0, n1 = [int(row["recorded_closes"]) for row in (prior, later)]
            a, b = (optional_rate(int(row["peak_hour_count"]), n)
                    for row, n in ((prior, n0), (later, n1)))
            enough = p90 is not None and min(n0, n1) >= design["minimum_observed_closures"]
            peak = enough and b - p90 >= design["excess_vs_baseline_p90_pp"] and b - a >= design["excess_vs_matched_month_pp"]
            result.append({"complaint_type": name, "month": month, "prior_observed_closes": n0,
                "current_observed_closes": n1, "baseline_months": len(baseline), "baseline_p90_pct": format_pct(p90),
                "prior_peak_hour_pct": format_pct(a), "current_peak_hour_pct": format_pct(b),
                "current_peak_hour_count": later["peak_hour_count"],
                "current_intake_dates_in_peak": later["intake_dates_in_largest_hour"],
                "current_largest_exact_group": later["largest_exact_group"],
                "state": "recording_review_candidate" if peak else NO_ESCALATION if enough else INSUFFICIENT})
    return result


def derive(results: Path, scope: dict) -> tuple[dict, dict]:
    proof, core = load_core(results, scope)
    policy = scope["policy"]
    if (policy["primary_days"] not in scope["followup_days"] or policy["minimum_known"] <= 0
            or policy["decline_pp"] <= 0):
        raise ValueError("The decision policy needs supported windows and positive thresholds.")
    lookup = read_window(core["cohorts"])
    years, months = matched_months(scope)
    outputs, category_states = window_tables(lookup, scope, years, months)
    paired, annual, mix = intake_tables(lookup, core["intake"], scope, years, months)
    outputs.update({"intake_pairs.csv": paired, "annual_summary.csv": annual, "mix_bridge.csv": mix,
                    "clock_review.csv": clock_screen(core["clock"], scope, years, months)})
    ordering = [PRIORITY, RECURRENT, TEMPORARY, QUALITY, INCONCLUSIVE, INSUFFICIENT, NO_ESCALATION]
    observed = {row["state"] for row in category_states.values()}
    state = next(item for item in ordering if item in observed)
    decision = {
        "analysis_version": scope["analysis_version"], "state": state, "action": ACTION[state],
        "comparison_years": list(years), "paired_months": months, "primary_days": policy["primary_days"],
        "policy_sha256": fingerprint(policy), "cohort_scope_sha256": proof["cohort_scope_sha256"],
        "source_manifest_sha256": proof["source_manifest_sha256"], "source_records": proof["source_records"],
        "categories": {name: {**values, "month_states": {str(key): value
                        for key, value in values["month_states"].items()}} for name, values in category_states.items()},
    }
    return decision, outputs


def write_decisions(results: Path, scope: dict) -> dict:
    try:
        decision, outputs = derive(results, scope)
    except DataQualityFailure as exc:
        write_json(results / "decision.json", {"analysis_version": scope["analysis_version"],
                                               "state": DATA_FAILURE, "action": ACTION[DATA_FAILURE],
                                               "failed_check": str(exc)})
        raise
    for name, rows in outputs.items():
        write_csv(results / name, rows)
    write_json(results / "decision.json", decision)
    return decision


def verify_decisions(results: Path, scope: dict) -> tuple[dict, dict]:
    decision, expected = derive(results, scope)
    if json.loads((results / "decision.json").read_text(encoding="utf-8")) != decision:
        raise DataQualityFailure("The decision does not follow from the reconciled evidence and current policy.")
    for name, rows in expected.items():
        with (results / name).open(encoding="utf-8-sig", newline="") as stream:
            actual = csv.DictReader(stream)
            recomputed = [{key: "" if value is None else str(value) for key, value in row.items()} for row in rows]
            if actual.fieldnames != list(rows[0]) or list(actual) != recomputed:
                raise DataQualityFailure(f"A derived result changed after reconciliation: {name}.")
    return decision, expected


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", default=Path("config/analysis.json"), type=Path)
    parser.add_argument("--results", required=True, type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    try:
        scope = read_monthly_scope(args.scope)
        decision = verify_decisions(args.results, scope)[0] if args.verify else write_decisions(args.results, scope)
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as exc:
        parser.exit(1, f"Decision output held: {exc}\n")
    print(f'Monthly decision state: {decision["state"]}.')


if __name__ == "__main__":
    main()
