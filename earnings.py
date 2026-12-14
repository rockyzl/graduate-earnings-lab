"""Census cohort lookup and deterministic, source-verified explanations."""

import csv
import gzip
import hashlib
import json
import re
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
from types import MappingProxyType


ROOT = Path(__file__).resolve().parent
REFERENCE = ROOT / "reference"
STATES = ("CO", "IL")
KEY_FIELDS = ("state", "cipcode", "grad_cohort")
AMOUNTS = ("y5_p25_earnings", "y5_p50_earnings", "y5_p75_earnings")
RAW_FIELDS = (
    "agg_level_pseo", "degree_level", "cip_level", "cipcode", "grad_cohort",
    "grad_cohort_years", "status_y5_earnings", *AMOUNTS,
)
AMOUNT_MAX = str(2**63 - 1)
SOURCE_NAME = "U.S. Census Bureau PSEO 2026Q2"
SCOPE = "Historical earnings for cohorts at participating institutions."
PUBLISHED_TEMPLATE = (
    "For this cohort, median annual earnings five years after graduation were "
    "${y5_p50_earnings:,}. The middle half ranged from "
    "${y5_p25_earnings:,} to ${y5_p75_earnings:,} in 2023 dollars."
)
REFUSALS = {
    "suppressed": "Census suppressed the estimate for this cohort.",
    "unavailable": "Census did not publish a fifth-year estimate for this cohort.",
    "duplicate": "Multiple source rows match this cohort. The service withheld the estimate.",
    "invalid_earnings": "The earnings triplet failed validation. The service withheld the estimate.",
    "unknown_status": "The source status is unrecognized. The service withheld the estimate.",
    "not_found": "No matching cohort appears in this dataset.",
}


@dataclass(frozen=True)
class Result:
    state: str
    cipcode: str
    grad_cohort: str
    grad_cohort_years: int | None
    status: str
    status_y5_earnings: str | None = None
    y5_p25_earnings: int | None = None
    y5_p50_earnings: int | None = None
    y5_p75_earnings: int | None = None


FIELDS = tuple(Result.__dataclass_fields__)


def read_sources():
    """Yield each state and its projected raw rows after integrity checks."""
    with (REFERENCE / "sources.csv").open(newline="", encoding="utf-8") as file:
        manifest = list(csv.DictReader(file))
    if sorted(row["state"] for row in manifest) != list(STATES):
        raise ValueError("Expected one checksum entry per state")
    for entry in manifest:
        state = entry["state"]
        path = REFERENCE / f"pseoe_{state.lower()}.csv.gz"
        with path.open("rb") as raw:
            if hashlib.file_digest(raw, "sha256").hexdigest() != entry["sha256"]:
                raise ValueError(f"Checksum mismatch for {path.name}")
            raw.seek(0)
            with gzip.open(raw, "rt", newline="", encoding="utf-8") as file:
                rows = csv.DictReader(file)
                if not set(RAW_FIELDS).issubset(rows.fieldnames or ()):
                    raise ValueError(f"Missing source columns in {path.name}")
                projection = [{name: row[name] for name in RAW_FIELDS} for row in rows]
        if len(projection) != int(entry["source_rows"]):
            raise ValueError(f"Row count mismatch for {path.name}")
        yield state, projection


def valid_codes(cipcode, cohort):
    return (
        re.fullmatch(r"[0-9]{2}", cipcode) is not None
        and re.fullmatch(r"[0-9]{4}", cohort) is not None
        and cohort != "0000"
    )


def valid_key(state, cipcode, cohort):
    return state in STATES and valid_codes(cipcode, cohort)


def parse_amount(value):
    if not re.fullmatch(r"[0-9]+", value or ""):
        return None
    digits = value.lstrip("0") or "0"
    if (len(digits), digits) > (len(AMOUNT_MAX), AMOUNT_MAX):
        return None
    return int(digits)


def classify(key, rows):
    if len(rows) != 1:
        return Result(*key, 3, "duplicate")
    row = rows[0]
    flag = row["status_y5_earnings"] or None
    if flag != "1":
        status = {"-1": "unavailable", "5": "suppressed"}.get(flag, "unknown_status")
        return Result(*key, 3, status, flag)
    p25, p50, p75 = (parse_amount(row[name]) for name in AMOUNTS)
    if None in (p25, p50, p75) or not p25 <= p50 <= p75:
        return Result(*key, 3, "invalid_earnings", flag)
    return Result(*key, 3, "published", flag, p25, p50, p75)


def build_index(sources):
    groups = defaultdict(list)
    for state, rows in sources:
        for row in rows:
            selectors = (row["agg_level_pseo"], row["degree_level"], row["cip_level"], row["grad_cohort_years"])
            cipcode, cohort = row["cipcode"], row["grad_cohort"]
            if selectors == ("34", "05", "2", "3") and valid_codes(cipcode, cohort):
                groups[state, cipcode, cohort].append(row)
    return MappingProxyType({key: classify(key, rows) for key, rows in groups.items()})


def lookup(index, key):
    return index.get(key, Result(*key, None, "not_found"))


def explain(result):
    if result.status != "published":
        return REFUSALS[result.status]
    return PUBLISHED_TEMPLATE.format_map(asdict(result))


def payload(result):
    return {
        "result": asdict(result),
        "explanation": explain(result),
        "source": SOURCE_NAME,
        "scope": SCOPE,
    }


def verified_json(candidate, index, key):
    """Allow only the exact structured result and explanation for the requested key."""
    record = lookup(index, key)
    fields = asdict(record)
    template = PUBLISHED_TEMPLATE if record.status == "published" else REFUSALS[record.status]
    expected = json.dumps(
        {"result": fields, "explanation": template.format_map(fields), "source": SOURCE_NAME, "scope": SCOPE},
        sort_keys=True,
        allow_nan=False,
    )
    actual = json.dumps(candidate, sort_keys=True, allow_nan=False)
    if actual != expected:
        raise ValueError("Response failed source verification")
    return expected.encode("utf-8")
