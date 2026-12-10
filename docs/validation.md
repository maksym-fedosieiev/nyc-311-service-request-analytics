# Validation

## Source integrity

The acquisition retrieved 14,293 unique requests in pages of 5,000, 5,000 and 4,293. It checked the seven-field schema, strict ordering by creation timestamp and request key, exact page sizes, file hashes and in-scope rows. Publisher totals matched all 48 month-and-category groups before and after capture. The publisher controls and projection share a source, and stable revision indicators do not make a series of API responses a transaction. [Source manifest](../data/source_manifest.json) · [Publisher reconciliation](../results/publisher_reconciliation.csv)

All 71 empty closing dates had compatible open status. Another 27 records had dates with incompatible statuses and were classified as unknown. The checked extract showed zero intake duplicates, zero malformed or reversed closing dates and zero ambiguous or nonexistent local clock values. Fixtures exercise daylight-saving transitions independently of the observed data. [Monthly quality profile](../results/quality_months.csv)

## Counts, decisions and figures

| Check | Evidence |
|---|---|
| Execute SQL and independently compute results from the frozen CSV files in Python | 144 cohort cells, 1,152 exact count checks, 432 share/bound checks and 624 diagnostic checks. [Assurance](../results/analysis_assurance.json) · [Cohort reconciliation](../results/cohort_reconciliation.csv) |
| Check policy and paired results | 72 paired comparisons recalculated, with additional threshold, minimum-size and leave-one-month-out checks. [Independent control](../results/independent_review.json) |
| Verify published inputs and outputs offline | The source-manifest digest, aggregate hashes and every derived comparison are checked. Figure manifests bind the input tables, font files and seven issued graphics. [Figure hashes](../figures/manifest.json) |
| Exercise known failure modes | 18 tests passed. They cover empty cohorts, leap day and December cutoffs, source pagination, unknown states, insufficient eligibility, threshold logic, and altered tables, source receipts and figures. The suite carries forward 16 full-year checks and adds two release checks. January and other historical tests remain in the private repository. [Tests](../tests/test_monthly_analysis.py) · [Release integrity tests](../tests/test_release_integrity.py) |

The standalone candidate preserves all 17 analytical output files byte for byte against the full-year implementation, including the decision and decomposition. Two assurance files were regenerated for the standalone scope. Their quantitative evidence is preserved, while the prior January bridge and historical review text remain in the private working project.

## Reproduction and review scope

The candidate was tested in a clean virtual environment. An offline run checked the published aggregates and reproduced the graphics. A live same-scope API acquisition ran separately, and the owner-side replay recalculated the full-year results from the original frozen input. The publisher can revise historical records, so only the original frozen inputs support the exact replay. [Replay routes](reproduction.md)

Automated fixture tests check declared behaviors and failure modes. The author-side control compares two implementations against the same source rows. A separate AI-assisted review of the prior handoff examined its tests, package integrity, derived results and graphic regeneration, without running the complete raw-data analysis. An independent human review has not been recorded.
