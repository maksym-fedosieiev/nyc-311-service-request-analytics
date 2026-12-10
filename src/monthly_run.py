"""Build and reconcile monthly cohorts from a verified NYC 311 snapshot."""

import argparse
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo

from .io_utils import write_csv, write_json
from .monthly_core import grid_keys, independent_cohorts, populate, reconcile_cohorts, sql_cohorts, stage_monthly
from .monthly_diagnostics import diagnostics
from .monthly_scope import periods, read_monthly_scope
from .monthly_source import verify_snapshot
from .scope_identity import fingerprint


CORE_FILES = {
    "cohort_windows.csv", "cohort_reconciliation.csv", "publisher_reconciliation.csv",
    "intake_months.csv", "weekday_exposure.csv", "closure_distribution.csv",
    "clock_concentration.csv", "hour_of_day.csv", "quality_months.csv",
}


def cohort_contract(scope: dict) -> str:
    return fingerprint({key: value for key, value in scope.items() if key != "policy"})


def hashes(directory: Path, names: set[str]) -> dict[str, str]:
    return {name: sha256((directory / name).read_bytes()).hexdigest() for name in sorted(names)}


def run_monthly(scope_path: Path, raw: Path, manifest_path: Path, out: Path) -> dict:
    scope = read_monthly_scope(scope_path)
    manifest, pages, publisher = verify_snapshot(scope, raw, manifest_path)
    zone = ZoneInfo(scope["timezone"])
    receipt = datetime.fromisoformat(manifest["completed_utc"])
    if receipt.tzinfo is None:
        raise ValueError("Capture time must specify its UTC offset.")
    revision = datetime.fromtimestamp(manifest["metadata_verified_before_and_after"]["rows_updated_at_epoch"], timezone.utc)
    observed_date = min(receipt.astimezone(zone).date(), revision.astimezone(zone).date())
    needed = max(period.cutoff(scope["distribution_days"]) for period in periods(scope))
    if observed_date < needed:
        raise ValueError("The capture lacks full observation for the approved longest horizon.")

    groups = stage_monthly(pages, scope["timezone"])
    expected, weekdays = independent_cohorts(pages, scope)
    with closing(sqlite3.connect(":memory:")) as db:
        populate(db, groups, scope)
        cohorts = sql_cohorts(db, scope)
        cohort_audit = reconcile_cohorts(cohorts, expected)
        tables, checks = diagnostics(db, groups, weekdays, scope, cohorts)
    publisher_output = []
    for period, category in grid_keys(scope):
        count = len(groups.get((period.key, category), []))
        number = publisher[period.key, category]
        if count != number:
            raise ValueError("Staged population differs from the same-source month/category counts.")
        publisher_output.append({"intake_month": period.key, "complaint_type": category,
                                 "staged": count, "publisher_before_after": number, "residual": count - number})

    tables.update({"cohort_windows.csv": cohorts, "cohort_reconciliation.csv": cohort_audit,
                   "publisher_reconciliation.csv": publisher_output})
    for name, rows in tables.items():
        write_csv(out / name, rows)
    proof = {
        "state": "PASS", "analysis_version": scope["analysis_version"], "cohort_scope_sha256": cohort_contract(scope),
        "source_manifest_sha256": sha256(manifest_path.read_bytes()).hexdigest(),
        "verified_source_files": len(manifest["assets"]), "source_records": manifest["records"],
        "duplicate_or_out_of_scope_intake": 0, "publisher_group_controls": len(publisher_output),
        "cohort_cells": len(cohorts), "cohort_exact_count_checks": len(cohorts) * 8,
        "cohort_exact_rate_checks": len(cohorts) * 3, "exploratory_checks": dict(checks),
        "exploratory_check_count": sum(checks.values()), "known_snapshot_coverage_date": observed_date.isoformat(),
        "latest_required_date": needed.isoformat(), "sqlite": sqlite3.sqlite_version,
        "checked_output_sha256": hashes(out, set(tables)),
        "independence": "SQLite and Python use distinct parsing and calendar calculations on the same source rows.",
    }
    write_json(out / "analysis_assurance.json", proof)
    return proof


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", default=Path("config/analysis.json"), type=Path)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--raw-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        proof = run_monthly(args.scope, args.raw_dir, args.manifest, args.out)
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        parser.exit(1, f"Monthly analysis held: {exc}\n")
    print(f'Reconciled {proof["cohort_cells"]} monthly cohort cells and {proof["exploratory_check_count"]} diagnostic controls.')


if __name__ == "__main__":
    main()
