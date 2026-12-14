# Reproduce the BigQuery checks

[See the saved results](verification/README.md) for a review that requires no Google account. To rerun the queries, use a project where you may create BigQuery jobs. Check your billing settings first. The commands below assume an authenticated Google Cloud CLI and a Bash shell in the repository root.

## Full data and four lookup requests

The [verification query](verification/verify.sql) uses query-scoped expressions for the two inputs and the earnings view. It runs the same classification logic as [the view definition](sql/cohort_earnings.sql) and combines four sets of [lookup parameters](sql/lookup.sql) in a single join. There is no need to create a permanent dataset.

The [parameter file](verification/parameters.json) holds ten columns of public data in 38 batches and twelve string values for the four lookups. Batches use a newline between rows and a vertical bar between fields. The input retains leading zeros. Running `python -B lab.py stage` separately produces the two projected CSVs and an explicit schema for inspection.

```bash
PROJECT_ID='your-project-id'
bq --project_id="$PROJECT_ID" --location=US query \
  --use_legacy_sql=false --dry_run --maximum_bytes_billed=10485760 \
  --parameter=verification/parameters.json < verification/verify.sql
```

Review the estimate before continuing. The full-data query sends the values as named parameters. A zero-byte table scan is expected with this input method. It says nothing about the cost of scanning stored tables.

```bash
bq --project_id="$PROJECT_ID" --location=US --format=json --quiet query \
  --use_legacy_sql=false --use_cache=false --maximum_bytes_billed=10485760 \
  --parameter=verification/parameters.json --max_rows=1000 \
  < verification/verify.sql > run.json
```

The result contains 425 `audit` rows, four `lookup` rows and two `source` counts. Each payload is a JSON string. To extract a fresh CSV in the same column order and compare it to the reference, run the following with Python 3.11 or newer.

```bash
python -c '
import csv, json
from pathlib import Path
rows = json.loads(Path("run.json").read_text(encoding="utf-8-sig"))
audit = [json.loads(r["payload"]) for r in rows if r["kind"] == "audit"]
with open("verification/bigquery-results.csv", newline="") as baseline:
    fields = next(csv.reader(baseline))
with open("run.csv", "w", newline="") as out:
    w = csv.DictWriter(out, fieldnames=fields)
    w.writeheader()
    w.writerows(audit)
for row in rows:
    if row["kind"] != "audit":
        print(row["kind"], row["payload"])
'
python -B lab.py compare run.csv
```

Expect zero discrepancies, 23,110 Colorado input rows and 51,414 Illinois input rows. Check all four cases against [the saved lookups](verification/lookup-results.csv).

## Synthetic regression test

The [fixture script](sql/fixture.sql) is independent of the public snapshots. It creates eight temporary tables and tests three conditions. It can incur query and temporary storage charges. [BigQuery manages the temporary tables](https://docs.cloud.google.com/bigquery/docs/multi-statement-queries#temporary_tables).

```bash
bq --project_id="$PROJECT_ID" --location=US query \
  --use_legacy_sql=false < sql/fixture.sql
```

The expected final row contains `PASS` and `fixture_groups = 10`. The assertions check all grouped results, a successful lookup and a missing lookup. The missing lookup must return exactly one row with status `not_found` and null earnings.

## Scope of this run

The verified cloud work covers the GoogleSQL query and synthetic regression script. The Python API runs locally. The optional deployment pattern in [the view definition](sql/cohort_earnings.sql) requires replacing the project and dataset placeholders with your own staging tables. The recorded run did not deploy that persistent view.
