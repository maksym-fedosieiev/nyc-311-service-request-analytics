# Source and use

| Item | Definition |
|---|---|
| Publisher | City of New York, NYC Open Data |
| Dataset | [311 Service Requests from 2020 to Present](https://data.cityofnewyork.us/api/views/erm2-nwe9), ID `erm2-nwe9` |
| Scope | DSNY, Staten Island, Illegal Dumping and Missed Collection, created from 2023-01-01 inclusive to 2025-01-01 exclusive |
| Frozen extract | 14,293 records, collected 10 December 2026 UTC, with the same publisher revision indicators for the count and projection responses |
| Version details | [Source manifest](source_manifest.json) records the exact requests, timestamps, sizes, hashes and publisher indicators |

The acquisition requests seven fields. The request key identifies source rows for validation and deduplication. Creation and closing timestamps support the cohorts and follow-up windows. Agency, borough and category enforce scope, and the status field is checked against the recorded closing timestamp. The repository provides aggregate counts and a manifest. The authorized private working area retains the frozen row-level files.

## Licenses and terms

- **Original program code.** The copyright holder licenses the original code under the [MIT License](../LICENSE).
- **NYC Open Data.** Use the City's [Open Data terms](https://data.cityofnewyork.us/stories/s/Terms-of-Use/k9k7-3cje) and [public policies](https://cityofnewyork.github.io/opendatatsm/publicpolicies.html) for source data. The policies link to the NYC.gov terms, privacy policy and additional terms set by the data providers. The project's aggregate outputs identify the source, filtered scope and extract version.
- **Fonts.** Source Sans 3 and Source Serif 4 are covered by the [bundled SIL Open Font License 1.1 notices](../assets/fonts/README.md).
- **Third-party dependencies.** [requirements.txt](../requirements.txt) lists the pinned packages. Each dependency retains the license and notices supplied with its distribution.
