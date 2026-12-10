"""Verify the analytical exports, their source manifest and the issued figures offline."""

import argparse
import json
from pathlib import Path

from .diagnose import DataQualityFailure
from .monthly_decisions import verify_decisions
from .monthly_run import hashes
from .monthly_scope import read_monthly_scope, source_scope


FONTS = Path(__file__).resolve().parents[1] / "assets/fonts"
FONT_FILES = {"SourceSans3-Regular.ttf", "SourceSans3-Semibold.ttf", "SourceSerif4-Regular.ttf"}
FIGURE_INPUTS = {
    "request-intake": ["annual_summary.csv", "intake_months.csv"],
    "closure-performance": ["annual_summary.csv"],
    "early-closure-delays": ["annual_summary.csv", "window_pairs.csv"],
    "overview": ["annual_summary.csv", "decision.json", "intake_months.csv", "window_pairs.csv"],
}
FIGURE_FILENAMES = {f"{stem}.{suffix}" for stem in FIGURE_INPUTS if stem != "overview"
                    for suffix in ("svg", "png")} | {"overview.png"}


def checked_results(results: Path, scope: dict, source_manifest: Path) -> tuple[dict, dict]:
    decision, derived = verify_decisions(results, scope)
    manifest = json.loads(source_manifest.read_bytes())
    if (hashes(source_manifest.parent, {source_manifest.name})[source_manifest.name] != decision["source_manifest_sha256"]
            or manifest["scope"] != source_scope(scope)
            or manifest["records"] != decision["source_records"]):
        raise DataQualityFailure("The source manifest does not match the checked analytical exports.")
    return decision, derived


def figure_manifest(results: Path, figures: Path, decision: dict) -> dict:
    input_names = {name for inputs in FIGURE_INPUTS.values() for name in inputs}
    return {
        "data_revision": decision["analysis_version"],
        "source_manifest_sha256": decision["source_manifest_sha256"],
        "figure_inputs": FIGURE_INPUTS,
        "evidence_sha256": hashes(results, input_names),
        "font_sha256": hashes(FONTS, FONT_FILES),
        "figure_sha256": hashes(figures, FIGURE_FILENAMES),
    }


def verify_figures(results: Path, figures: Path, decision: dict) -> None:
    actual = json.loads((figures / "manifest.json").read_bytes())
    if actual != figure_manifest(results, figures, decision):
        raise DataQualityFailure("An issued figure, input or font differs from the figure manifest.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope", type=Path, default=Path("config/analysis.json"))
    parser.add_argument("--results", type=Path, default=Path("results"))
    parser.add_argument("--manifest", type=Path, default=Path("data/source_manifest.json"))
    parser.add_argument("--figures", type=Path, default=Path("figures"))
    parser.add_argument("--compare-figures", type=Path, help="Compare a regenerated figure folder to the issued files.")
    options = parser.parse_args()
    try:
        decision, _ = checked_results(options.results, read_monthly_scope(options.scope), options.manifest)
        verify_figures(options.results, options.figures, decision)
        if options.compare_figures:
            verify_figures(options.results, options.compare_figures, decision)
            if hashes(options.compare_figures, FIGURE_FILENAMES) != hashes(options.figures, FIGURE_FILENAMES):
                raise DataQualityFailure("The regenerated graphics differ from the issued graphics.")
    except (OSError, ValueError, TypeError, KeyError) as error:
        parser.exit(1, f"Verification stopped: {error}\n")
    print(f'Verified source manifest, analytical exports and {len(FIGURE_FILENAMES)} graphics. '
          f'Decision: {decision["state"]}.')


if __name__ == "__main__":
    main()
