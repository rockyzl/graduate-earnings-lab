# Verification record

The December 13, 2026 run used Google BigQuery in the US region and Python 3.12 locally. The files below contain public data and test results. Cloud account identifiers and console links are omitted.

| Check | Observed result | Review |
| --- | --- | --- |
| Source integrity | Two compressed file checksums matched. Colorado had 23,110 rows and Illinois had 51,414. | [Source hashes](../reference/sources.csv) |
| BigQuery output | 425 unique keys, zero discrepancies against the reference, query cache disabled | [Result CSV](bigquery-results.csv) |
| Disclosure rules | 358 published, 61 unavailable, 6 suppressed. All 67 restricted or missing rows have three empty earnings fields. | [Classification SQL](../sql/cohort_earnings.sql) |
| Lookup behavior | Four cases passed. Only the published case returns earnings. | [Lookup CSV](lookup-results.csv) |
| Synthetic GoogleSQL | 12 statements succeeded, including 3 assertions over 10 test groups | [Test script](../sql/fixture.sql) |
| Local verification | Python and SQLite each matched the reference. All 10 tests passed. | [Test log](tests.txt) |

## Read a row

The key `IL,11,2016` refers to Illinois, field 11 and graduation years 2016–2018. The fifth-year earnings percentiles are 74,812, 104,778 and 150,048 in 2023 dollars. The source status is `1`. The same field in the 2019 cohort has status `-1`, which means unavailable. A source status of `5` means suppressed. A missing key has no source flag.

Open the CSVs as text or explicitly import the codes as strings. Spreadsheet software may drop the leading zero in a field like `01`.

[Reproduce the cloud run](../BIGQUERY.md) · [View the project](../README.md)
