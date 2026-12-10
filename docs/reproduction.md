# Reproduction

Run from the repository root. The reference environment is Windows x64 with Python 3.12.14, SQLite 3.53.1, and the versions in [requirements.txt](../requirements.txt). SQLite is supplied by Python. Matplotlib renders graphics, tzdata supplies New York timezone rules, and certifi provides an HTTPS trust bundle.

Create a virtual environment with `python -m venv .venv` and activate it with `.venv/Scripts/Activate.ps1` in PowerShell or `source .venv/bin/activate` on a POSIX shell. Use the Python interpreter in that environment.

## A. Verify the issued files without source rows

```bash
python -m pip install -r requirements.txt
python -m pip check
python -m unittest discover -s tests -v
python -m src.verify
```

Check the delivered archive or individual files against the distributed SHA-256 inventory to confirm the exact release. The verifier checks the source-manifest fingerprint, reconciled output hashes, recomputed comparisons and the issued graphics against their [figure manifest](../figures/manifest.json). These checks apply to the files as issued.

## B. Run the analysis on a newly obtained publisher revision

Use an unused private raw directory and a new manifest path for each capture. The route stops on an inconsistent schema, page order, publisher count or revision indicator. Keep any newly downloaded rows private. A newer publisher revision can produce different rows and results.

```bash
python -m src.monthly_source acquire --raw-dir data/raw/current --manifest build/current-source.json
python -m src.monthly_source verify --raw-dir data/raw/current --manifest build/current-source.json
python -m src.monthly_run --raw-dir data/raw/current --manifest build/current-source.json --out build/current
python -m src.monthly_decisions --results build/current
python -m src.monthly_review --raw-dir data/raw/current --manifest build/current-source.json --results build/current
python -m src.monthly_charts --results build/current --manifest build/current-source.json --out build/current-figures
python -m src.verify --results build/current --manifest build/current-source.json --figures build/current-figures
```

## C. Replay the frozen published revision

The seven exact input files named in the [frozen manifest](../data/source_manifest.json) must be supplied separately. Place them in `data/raw/frozen` or use another private path. Reuse the issued manifest and a new destination. The full-year run uses these seven files.

```bash
python -m src.monthly_source verify --raw-dir data/raw/frozen --manifest data/source_manifest.json
python -m src.monthly_run --raw-dir data/raw/frozen --manifest data/source_manifest.json --out build/frozen
python -m src.monthly_decisions --results build/frozen
python -m src.monthly_review --raw-dir data/raw/frozen --manifest data/source_manifest.json --results build/frozen
python -m src.monthly_charts --results build/frozen --manifest data/source_manifest.json --out build/frozen-figures
python -m src.verify --results build/frozen --figures build/frozen-figures
```

The replay reads the frozen inputs and writes to new output paths. Its final command checks the regenerated results and figures against their own manifests. Use section D to compare them with the issued release. [Validation evidence](validation.md)

## D. Compare the replay with the issued release

**Byte-for-byte replay.** Use the reference environment, the bundled fonts and the matching rendering stack, including native libraries. From issued aggregates alone, use the following commands to compare all figure bytes.

```bash
python -m src.monthly_charts --out build/figures
python -m src.verify --compare-figures build/figures
```

For a full frozen replay from section C, compare each issued file in `results/` with its counterpart in `build/frozen/`, and run `python -m src.verify --compare-figures build/frozen-figures`. The strict figure check fails on any byte difference.

**Equivalence in another environment.** Verify the issued files and run section C, then review the differences.

1. Compare every CSV and `decision.json` byte for byte. Compare the independent review and assurance reports field by field. Record the `sqlite` version in `analysis_assurance.json` as runtime provenance. Analytical counts, rates, policy decisions and evidence hashes must agree.
2. Compare all four PNGs by dimensions and decoded RGBA pixels. For SVG, check equivalent geometry, labels, styles and internal reference targets. Compare the rendering at the same size in a common renderer. Account for any ID changes or alternate representations of zero without changing the artifacts.
3. Record the environments, file hashes and explanation of each difference. A difference stays open until its scope is established. Keep the issued manifests intact.

The generator already fixes Matplotlib’s `svg.hashsalt` and omits the SVG export date. A fixed salt stabilizes IDs for identical backend content. Different numeric serialization can still change the SVG bytes and IDs derived from that content. [Matplotlib SVG configuration](https://matplotlib.org/3.10.8/users/explain/customizing.html)
