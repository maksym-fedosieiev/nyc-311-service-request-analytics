# Analytical methodology

## Decision and measurement

The case asks whether changes in the timing of recorded closures warrant a targeted administrative process review. Compare the same calendar month in 2023 and 2024 for two DSNY categories in Staten Island. One intake is one registered request, deduplicated by its source key. Monthly counts and counts per calendar day are both available, including 28 days in February 2023 and 29 in February 2024. [Source and scope](../data/README.md) · [Intake comparisons](../results/intake_pairs.csv)

Each request belongs to the local month of creation. Follow-up windows are 7, 14 and 30 New York calendar days. The request deadline is its opening date plus the window, inclusive. The maturity cutoff for a month and window is the last day of the month plus that window. A request enters the mature population if its deadline is on or before the cutoff. Source coverage also reaches the 90-day diagnostic horizon for late December 2024. [Cohort SQL](../sql/monthly_cohorts.sql)

| Reported quantity | Rule |
|---|---|
| Known | Mature request with a consistent recorded closure or a compatible open status and blank closure date |
| Unknown | Contradictory status and date, a missing date with an incompatible status, or an unusable closure timestamp |
| Recorded on time | Known request with valid `Closed` status and recorded closure on or before its individual deadline |
| Recorded closure share | Timely count divided by known count. An empty denominator produces a missing share. |
| Known without a timely record | Known count minus timely count. Includes closures after the individual deadline and compatible open states without a record. |

For all mature requests, the lower scenario assigns none of the unknowns to the timely numerator. The upper scenario assigns all of them to it. To bound the difference between years, take the current lower bound minus the prior upper bound, and the current upper minus the prior lower. These are deterministic scenarios for missing outcomes. Annual and pooled shares sum counts before division. [Cohort results](../results/cohort_windows.csv) · [Paired comparison and bounds](../results/window_pairs.csv)

## Review policy

At day 14, a pair must have at least 50 known requests in each year and a decrease of at least 5 percentage points even under the least adverse unknown-state assignment. Quality review takes precedence at over 10% unknown in either year or an unknown-share gap over 5 percentage points. At least three supported pairs in at least two quarters are required for a recurrent signal. Priority review also requires increases in the absolute count without timely records in at least two of the supported months and at least five additional records net across those months.

The sensitivity table varies the decline threshold from 2 to 8 points, the minimum known count from 30 to 1,000, and the recurrence requirement from two to four months. A zero eligible count gives insufficient observations. The separate control also reruns the annual estimate after removing each matched month in turn. [Configuration](../config/analysis.json) · [Sensitivity and recurrence](../results/threshold_sensitivity.csv) · [Separate review calculations](../results/independent_review.json)

## Composition, timing and limitations

The pooled change is the sum of two terms for each category. The within-category term multiplies the change in a category's recorded-closure share by its mean weight across years. The composition term multiplies the change in weight by the category's mean share. Category weights use known requests. The method checks that the two components exactly reproduce the observed pooled change. [Decomposition](../results/mix_bridge.csv)

Within the 90-day diagnostic window, closure-day percentiles are calculated only for requests with a valid recorded closure. The table keeps the remaining known and unknown states visible. Hour-of-day counts describe recorded timestamps. The source has local calendar values without an explicit UTC offset. Local daylight-saving ambiguities are checked, and elapsed-hour duration is outside the measurement contract. [Closure distribution](../results/closure_distribution.csv) · [Clock diagnostics](../results/clock_review.csv)

Recorded closure describes administrative reporting. Actual service completion and causes of timing changes require corroborating operational evidence. Two years in the scoped categories support recurrence across matched months. Status history and richer service or reporting-channel data would be needed to investigate mechanisms. [NYC 311 reporting definitions](https://www.nyc.gov/site/311reporting/faq/faq.page)
