# Graduate Earnings Lab

**What can a student learn about earnings five years after graduation?** For computer and information sciences graduates at participating Illinois institutions, the 2016–2018 bachelor's cohort had median annual earnings of **$104,778**. The middle half earned between **$74,812 and $150,048**. For the next cohort, the Census Bureau published no fifth-year estimate.

This independent project uses **Google BigQuery** and a **Python API** to show where an earnings dashboard can give a number and where it should explain a gap.

[View four example lookups](verification/lookup-results.csv) · [Explore 425 cohorts](verification/bigquery-results.csv) · [Read the SQL](sql/cohort_earnings.sql) · [Reproduce the BigQuery run](BIGQUERY.md)

![Fifth-year earnings for Illinois bachelor's graduates in CIP 11. The median rose from $83,557 for 2001–2003 to $104,778 for 2016–2018. The 2019–2021 estimate is unavailable.](verification/illinois-earnings.png)

The spread matters. The middle 50% of the 2016–2018 cohort spans **$75,236**. A single median would hide that variation. The range describes observed earnings across graduates. It cannot predict an individual’s pay or quantify the uncertainty of the median.

## How the dashboard handles a missing number

| Example request | Result | What a student sees |
| --- | --- | --- |
| Illinois · field 11 · 2016–2018 | `published` | Median and 25th–75th percentile range |
| Illinois · field 11 · 2019–2021 | `unavailable` | No fifth-year estimate is available |
| Colorado · field 10 · 2016–2018 | `suppressed` | The Census Bureau withheld the estimate |
| Colorado · test code 99 · 2016–2018 | `not_found` | No matching cohort exists in the extract |

A missing value stays empty. The [Python service](api.py) uses fixed text templates and checks the response against the source row before returning it. A test injects an unsupported amount into the explanation and verifies that the service rejects it. [Inspect the responses](sample-output.json) or [read the tests](test_lab.py).

## How the results were checked

The [BigQuery run](verification/verify.sql) processed **74,524 public aggregate rows** from Colorado and Illinois. The SQL selects statewide bachelor's cohorts, groups them by state, two-digit field and graduation period, then checks for duplicate keys, disclosure flags and ordered percentiles. Each row represents an aggregate, so the source row count cannot be read as a count of graduates.

| State | Published | Unavailable | Suppressed | Total groups |
| --- | ---: | ---: | ---: | ---: |
| Colorado | 168 | 29 | 1 | 198 |
| Illinois | 190 | 32 | 5 | 227 |
| **Total** | **358** | **61** | **6** | **425** |

All **425** exported groups matched the [reference file](reference/audit-425.csv) on keys, status and earnings. All 67 groups with unavailable or suppressed results had empty earnings fields. Four lookup cases passed, along with three BigQuery assertions on synthetic data and ten local tests. [See the verification record](verification/README.md).

## Run locally

Python 3.11 or newer is sufficient. The two source snapshots are included. The local checks use the standard library and require no cloud credentials.

```sh
git clone https://github.com/rockyzl/graduate-earnings-lab.git
cd graduate-earnings-lab
python -B lab.py verify
python -B lab.py compare verification/bigquery-results.csv
python -B -m unittest -v
python -B api.py
```

With the local server running, open a [published cohort](http://127.0.0.1:8765/v1/earnings?state=IL&cipcode=11&grad_cohort=2016) or [a suppressed cohort](http://127.0.0.1:8765/v1/earnings?state=CO&cipcode=10&grad_cohort=2016). The server listens only on this computer. For a preview without running anything, use the [saved JSON examples](sample-output.json).

## Sources and limits

The [U.S. Census Bureau's Post-Secondary Employment Outcomes](https://lehd.ces.census.gov/data/pseo_documentation.html) cover participating institutions and graduates who meet the program's labor force attachment criteria. Values are annual earnings in 2023 dollars. [Field 11](https://nces.ed.gov/Ipeds/cipcode/cipdetail.aspx?cip=11&y=56) covers computer and information sciences and support services. The [source manifest](reference/sources.csv) identifies the two 2026 Q2 snapshots and their SHA-256 checksums. The Census download URLs can change with future releases.

Differences across cohorts can reflect differences in graduates, coverage and labor markets. These figures cannot establish a causal return to a degree or skill. The project uses public aggregates only. It contains no student-level records and makes no claim of institutional endorsement or FERPA certification.
