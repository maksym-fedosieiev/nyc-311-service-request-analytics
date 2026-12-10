"""Protect the source and graphic bindings of the standalone issue."""

from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
import unittest

from src.diagnose import DataQualityFailure
from src.monthly_scope import read_monthly_scope
from src.verify import checked_results, verify_figures


ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
MANIFEST = ROOT / "data/source_manifest.json"
FIGURES = ROOT / "figures"


class ReleaseIntegrityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.scope = read_monthly_scope(ROOT / "config/analysis.json")

    def test_changed_source_receipt_is_rejected_with_valid_aggregates(self) -> None:
        with TemporaryDirectory() as folder:
            changed = Path(folder) / MANIFEST.name
            changed.write_bytes(MANIFEST.read_bytes() + b"\n")
            with self.assertRaisesRegex(DataQualityFailure, "source manifest"):
                checked_results(RESULTS, self.scope, changed)

    def test_changed_image_is_rejected_with_valid_aggregates(self) -> None:
        decision, _ = checked_results(RESULTS, self.scope, MANIFEST)
        verify_figures(RESULTS, FIGURES, decision)
        with TemporaryDirectory() as folder:
            copy = Path(folder) / "figures"
            copytree(FIGURES, copy)
            edited = copy / "request-intake.svg"
            edited.write_bytes(edited.read_bytes().replace(b"</svg>", b"<!-- Changed --></svg>"))
            with self.assertRaisesRegex(DataQualityFailure, "differs from the figure manifest"):
                verify_figures(RESULTS, copy, decision)


if __name__ == "__main__":
    unittest.main()
