**English** | [Українська](README.uk.md)

# NYC 311 — Service Request Closure Analytics

**Missed Collection requests fell 43.39%, while the number without a recorded closure by day 7 rose from 46 to 152.** The early gap narrowed by day 14 and disappeared by day 30 among requests with known outcomes.

This independent portfolio case supports a decision for a hypothetical service-process lead. It uses 14,293 public NYC 311 requests received by the Department of Sanitation in Staten Island in 2023–2024, across Illegal Dumping and Missed Collection. A closure record measures an administrative status. [Static project overview](figures/overview.png) · [Source and scope](data/README.md)

## Findings at a glance

Closure measures in the table use requests with known states.

| Measure | 2023 | 2024 |
|---|---:|---:|
| Registered requests, both categories | 8,734 | 5,559 |
| Missed Collection requests | 6,766 | 3,830 |
| Missed Collection without a day-7 record | 46 | 152 |
| Missed Collection recorded closed by day 7 | 99.32% | 96.03% |
| Missed Collection recorded closed by day 14 | 99.99% | 99.32% |
| Missed Collection recorded closed by day 30 | 100% | 100% |

Total intake fell **36.35%**. The Missed Collection day-7 share fell **3.29 percentage points** and was lower in **10 of 12 matched months**. At day 14, **0 of 24** month-and-category comparisons met the pre-set review threshold of a 5-point decline. [Annual counts and denominators](results/annual_summary.csv) · [Matched-month comparisons](results/window_pairs.csv)

## Analytical results

### Registered intake fell in 11 of 12 matched months

![Monthly request counts in 2023 and 2024. Illegal Dumping fell from 1,968 to 1,729 and Missed Collection fell from 6,766 to 3,830.](figures/request-intake.png)

Missed Collection accounted for 2,936 of the 3,175 fewer requests. December was the exception to the overall monthly decline. [Open the SVG](figures/request-intake.svg) · [Monthly counts](results/intake_pairs.csv)

### The difference depends on the follow-up window

![Recorded closure shares by day 7, 14 and 30. Missed Collection was 99.32% versus 96.03% at day 7 and 100% in both years at day 30 among known states.](figures/closure-performance.png)

Illegal Dumping's 14-day share rose from 97.30% to 98.03%. The combined 14-day share fell 0.46 points, including 0.17 points attributable to changes in category weights. The figure uses a labeled 95–100% detail scale. [Open the SVG](figures/closure-performance.svg) · [Decomposition](results/mix_bridge.csv)

### More requests lacked an early closure record

![Known Missed Collection requests without a recorded closure by day 7 increased from 46 to 152. Paired monthly bars show the timing of those counts.](figures/early-closure-delays.png)

The annual day-7 decline persists when any one matched month is removed. July's 7-day decline crosses the 5-point threshold under some assignments of unknown states. At day 14, a 2-point sensitivity rule instead flags January, February and November for Missed Collection. [Open the SVG](figures/early-closure-delays.svg) · [Sensitivity results](results/threshold_sensitivity.csv)

## Recommended action

**Continue 14-day monitoring and examine how early Missed Collection closure records are entered.** Start with February and November. Use December as a comparison month with higher intake and a lower day-7 share. Request dated status history and service logs before making decisions about service performance or staffing. The review threshold is an illustrative choice for this case.

## Data, method and assurance

The Socrata API supplies a seven-field projection. Python verifies the manifest, defines monthly cohorts and classifies closure states. SQLite counts recorded closures within inclusive local-calendar windows. A separate Python pass reads the frozen CSVs and reconciles each cohort. Published shares use known mature states as the denominator. Scenario bounds show how the 27 unknown records could change comparisons. [Methodology](docs/methodology.md) · [Validation](docs/validation.md)

Automated tests, author-side independent calculations and a review of the aggregates with AI support cover different parts of the evidence. The AI review did not execute a full raw-data replay. No independent human review is recorded. The two-year, two-category scope supports comparison of recorded outcomes. Actual service completion, causes of change and long-run seasonality require other evidence.

## Reproduce the published analysis

With Python 3.12 in an activated virtual environment, run these commands from the repository root to test the code and verify the issued results and figures.

```bash
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python -m src.verify
```

Use `--compare-figures` for byte-for-byte figure comparison in the reference environment. On another platform, compare the analytical exports and decision separately and investigate any runtime or rendering differences. The guide covers both checks, replay from the private frozen inputs and acquisition of a current API revision. [Reproduction guide](docs/reproduction.md)

| Location | Purpose |
|---|---|
| `config/` and `data/` | Analysis settings, source definition and checksums |
| `src/` and `sql/` | Acquisition, cohort logic, assurance and figure generation |
| `tests/` | Calendar, source, decision and integrity regression tests |
| `results/` and `figures/` | Verified aggregate tables and accessible graphics |
| `docs/` | Metric definitions, validation evidence and replay commands |

**License.** The original project code is available under the [MIT License](LICENSE). The source data, bundled fonts and third-party dependencies retain their respective terms. [Data and third-party terms](data/README.md#licenses-and-terms)
