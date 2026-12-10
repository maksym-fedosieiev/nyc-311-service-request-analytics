"""Acquire or verify one coordinated, privacy-minimized NYC Open Data snapshot."""

import argparse
from collections import Counter
import csv
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import re
import ssl
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from .io_utils import write_json
from .monthly_scope import periods, read_monthly_scope, source_scope
from .stage import FIELDS, local_timestamp, projection_rows


HOST = "data.cityofnewyork.us"
DATASET = "erm2-nwe9"
BASE = f"https://{HOST}"
METADATA_URL = f"{BASE}/api/views/{DATASET}"
RESOURCE = f"{BASE}/resource/{DATASET}"
ORDER = "created_date ASC, unique_key ASC"
PAGE_SIZE = 5_000
MANIFEST_COLUMNS = {field: "calendar_date" if field in ("created_date", "closed_date") else "text"
                    for field in FIELDS}
TERMS = "https://cityofnewyork.github.io/opendatatsm/publicpolicies.html"


def guard_source(scope: dict) -> None:
    definition = source_scope(scope)
    if (definition["dataset_id"] != DATASET or definition["agency"] != "DSNY"
            or definition["borough"] != "STATEN ISLAND"
            or sorted(definition["categories"]) != ["Illegal Dumping", "Missed Collection"]
            or not "2023-01-01" <= definition["start"] < definition["end_exclusive"] <= "2025-01-01"):
        raise ValueError("This acquisition route is limited to the authorized NYC 311 scope.")


def where_clause(scope: dict) -> str:
    guard_source(scope)
    return ("agency='DSNY' AND borough='STATEN ISLAND' "
            "AND complaint_type IN ('Illegal Dumping','Missed Collection') "
            f"AND created_date >= '{scope['start']}T00:00:00' "
            f"AND created_date < '{scope['end_exclusive']}T00:00:00'")


def query_url(extension: str, query: dict) -> str:
    return f"{RESOURCE}.{extension}?{urlencode(query)}"


def count_url(scope: dict) -> str:
    return query_url("json", {
        "$select": "date_trunc_ym(created_date) AS intake_month, complaint_type, count(*) AS records",
        "$where": where_clause(scope),
        "$group": "date_trunc_ym(created_date), complaint_type",
        "$order": "intake_month, complaint_type", "$limit": 250,
    })


def projection_url(scope: dict, limit: int, offset: int) -> str:
    return query_url("csv", {"$select": ",".join(FIELDS), "$where": where_clause(scope),
                             "$order": ORDER, "$limit": limit, "$offset": offset})


def source_context(ca_file: Path | None) -> ssl.SSLContext:
    if ca_file is not None:
        return ssl.create_default_context(cafile=str(ca_file))
    try:
        import certifi
    except ImportError:
        return ssl.create_default_context()
    return ssl.create_default_context(cafile=certifi.where())


def read_official(url: str, context: ssl.SSLContext, allowed_types: set[str],
                  maximum: int) -> tuple[bytes, dict]:
    request = Request(url, headers={"User-Agent": "NYC311-Scoped-Analytics/1.0",
                                   "Cache-Control": "no-cache", "Pragma": "no-cache"})
    for attempt in range(3):
        try:
            with urlopen(request, context=context, timeout=45) as response:
                final = urlsplit(response.geturl())
                received_type = response.headers.get_content_type()
                if (response.status != 200 or final.scheme != "https" or final.hostname != HOST
                        or received_type not in allowed_types):
                    raise ValueError("Unexpected source origin, response status, or content type.")
                body = response.read(maximum + 1)
                if not body or len(body) > maximum:
                    raise ValueError("Empty or oversized source response.")
                return body, {
                    "url": url, "received_utc": datetime.now(timezone.utc).isoformat(),
                    "http_date": response.headers.get("Date"), "last_modified": response.headers.get("Last-Modified"),
                    "etag": response.headers.get("ETag"), "content_type": received_type,
                    "bytes": len(body), "sha256": sha256(body).hexdigest(),
                }
        except HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or attempt == 2:
                raise
            time.sleep(2 ** attempt)
        except (URLError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)
    raise AssertionError("Unreachable retry state.")


def metadata(body: bytes) -> dict:
    item = json.loads(body)
    fields = {col["fieldName"]: col["dataTypeName"] for col in item["columns"] if col["fieldName"] in FIELDS}
    if item["id"] != DATASET or fields != MANIFEST_COLUMNS or not item.get("rowsUpdatedAt"):
        raise ValueError("Publisher identity, revision or seven-field schema could not be verified.")
    return {"rows_updated_at_epoch": int(item["rowsUpdatedAt"]),
            "view_last_modified_epoch": int(item["viewLastModified"]), "schema": fields}


def grouped_counts(body: bytes, scope: dict) -> dict[tuple[str, str], int]:
    groups = {(period.key, category): 0 for period in periods(scope) for category in scope["categories"]}
    encountered = set()
    for record in json.loads(body):
        stamp = local_timestamp(record["intake_month"])
        if stamp is None or stamp.day != 1 or stamp.hour or stamp.minute or stamp.second or stamp.microsecond:
            raise ValueError("Publisher month boundary is not a calendar-month start.")
        key = (stamp.date().isoformat()[:7], record["complaint_type"])
        count = int(record["records"])
        if key not in groups or key in encountered or count < 0:
            raise ValueError("Publisher count groups are duplicated or outside the authorized scope.")
        groups[key] = count
        encountered.add(key)
    return groups


def projection_groups(pages: list[bytes], scope: dict) -> tuple[dict[tuple[str, str], int], int]:
    counts: Counter = Counter()
    seen = set()
    previous = None
    for page in pages:
        rows = projection_rows(page)
        for key, created, _, agency, category, borough, _ in rows:
            stamp = local_timestamp(created)
            if (not re.fullmatch("[0-9]+", key) or key in seen or stamp is None
                    or not scope["start"] <= stamp.date().isoformat() < scope["end_exclusive"]
                    or agency != scope["agency"] or borough != scope["borough"] or category not in scope["categories"]):
                raise ValueError("The acquired record fails scope, intake clock, or unique ID checks.")
            order = (stamp, key)
            if previous is not None and order <= previous:
                raise ValueError("Publisher page order is not strictly increasing.")
            previous = order
            seen.add(key)
            counts[stamp.date().isoformat()[:7], category] += 1
    return dict(counts), len(seen)


def verify_group_parity(counts: dict, observed: dict) -> None:
    if set(observed) - counts.keys() or any(observed.get(key, 0) != count for key, count in counts.items()):
        raise ValueError("Received projection does not match the publisher month/category controls.")


def revision_headers(assets: list[dict]) -> list[str]:
    return sorted({asset["last_modified"] for asset in assets
                   if asset["role"] in {"projection", "counts_before", "counts_after"} and asset["last_modified"]})


def acquire(scope: dict, directory: Path, manifest_path: Path, ca_file: Path | None = None,
            page_size: int = PAGE_SIZE) -> dict:
    guard_source(scope)
    if not 1 <= page_size <= PAGE_SIZE:
        raise ValueError("Page size must be between 1 and 5,000.")
    if manifest_path.exists():
        raise ValueError("A capture manifest already exists. Choose a separate snapshot path.")
    directory.mkdir(parents=True, exist_ok=False)
    context = source_context(ca_file)
    assets = []

    def receive(filename, role, url, types, maximum, offset=None):
        body, receipt = read_official(url, context, types, maximum)
        with (directory / filename).open("xb") as stream:
            stream.write(body)
        assets.append({"file": filename, "role": role, **receipt, "offset": offset})
        return body

    names = {"application/json"}
    pre_meta = metadata(receive("metadata-before.json", "metadata_before", METADATA_URL, names, 2_000_000))
    before = grouped_counts(receive("counts-before.json", "counts_before", count_url(scope), names, 200_000), scope)
    total = sum(before.values())
    print(f"Schema verified and publisher count-before returned {total} records across {len(before)} groups.", flush=True)
    csv_types = {"text/csv", "application/csv", "application/octet-stream"}
    pages = []
    for offset in range(0, total, page_size):
        limit = min(page_size, total - offset)
        body = receive(f"requests-{offset:08d}.csv", "projection", projection_url(scope, limit, offset),
                       csv_types, 4_000_000, offset)
        if len(projection_rows(body)) != limit:
            raise ValueError(f"Unexpected page length at offset {offset}. Hold this acquisition.")
        pages.append(body)
    observed, observed_total = projection_groups(pages, scope)
    verify_group_parity(before, observed)

    after = grouped_counts(receive("counts-after.json", "counts_after", count_url(scope), names, 200_000), scope)
    post_meta = metadata(receive("metadata-after.json", "metadata_after", METADATA_URL, names, 2_000_000))
    published_revisions = revision_headers(assets)
    if before != after or pre_meta != post_meta or len(published_revisions) > 1:
        raise ValueError("Publisher counts or revision changed during acquisition. Retry in a fresh private directory.")
    if observed_total != total:
        raise ValueError("Whole-snapshot row count does not match the group total.")
    manifest = {
        "dataset": DATASET, "publisher": "City of New York, NYC 311 Open Data",
        "terms": TERMS, "version": scope["analysis_version"], "scope": source_scope(scope),
        "projection": list(FIELDS), "order": ORDER, "page_size": page_size,
        "completed_utc": assets[-1]["received_utc"],
        "metadata_verified_before_and_after": pre_meta, "publisher_last_modified": published_revisions,
        "publisher_count_groups": len(before), "records": total, "assets": assets,
        "revision_limit": "Count and revision checks are same publisher evidence and not a transactional snapshot guarantee.",
    }
    write_json(manifest_path, manifest)
    return manifest


def verify_snapshot(scope: dict, directory: Path, manifest_path: Path) -> tuple[dict, list[bytes], dict]:
    guard_source(scope)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    if (manifest["dataset"] != DATASET or manifest["version"] != scope["analysis_version"]
            or manifest["scope"] != source_scope(scope)
            or manifest["projection"] != list(FIELDS) or manifest["order"] != ORDER):
        raise ValueError("The manifest does not match the selected cohort source contract.")
    revisions = revision_headers(manifest["assets"])
    if len(revisions) > 1 or manifest["publisher_last_modified"] != revisions:
        raise ValueError("The receipt revision evidence is inconsistent.")
    grouped_url = count_url(scope)
    expected_controls = {"metadata_before": METADATA_URL, "metadata_after": METADATA_URL,
                         "counts_before": grouped_url, "counts_after": grouped_url}
    pages = []
    controls = {}
    names = set()
    for asset in manifest["assets"]:
        filename, role = asset["file"], asset["role"]
        if not re.fullmatch(r"[a-z0-9-]+\.(csv|json)", filename) or filename in names:
            raise ValueError("Unsafe or repeated manifest filename.")
        names.add(filename)
        blob = (directory / filename).read_bytes()
        if len(blob) != asset["bytes"] or sha256(blob).hexdigest() != asset["sha256"]:
            raise ValueError(f"Frozen bytes changed: {filename}.")
        if role == "projection":
            pages.append((asset, blob))
        elif role in expected_controls and role not in controls and asset["url"] == expected_controls[role]:
            controls[role] = blob
        else:
            raise ValueError("Unexpected or repeated receipt role.")
    if controls.keys() != expected_controls.keys():
        raise ValueError("Before and after source controls are required.")
    before = grouped_counts(controls["counts_before"], scope)
    after = grouped_counts(controls["counts_after"], scope)
    revisions = [metadata(controls[key]) for key in ("metadata_before", "metadata_after")]
    if before != after or any(value != manifest["metadata_verified_before_and_after"] for value in revisions):
        raise ValueError("Frozen publisher controls and manifest revision disagree.")
    offsets = [asset["offset"] for asset, _ in pages]
    total_before = sum(before.values())
    size = manifest["page_size"]
    if not 1 <= size <= PAGE_SIZE or offsets != list(range(0, total_before, size)):
        raise ValueError("The projection inventory omits, reorders or duplicates a page.")
    blobs = [body for _, body in pages]
    for asset, body in pages:
        offset = asset["offset"]
        limit = min(size, total_before - offset)
        if len(projection_rows(body)) != limit or asset["url"] != projection_url(scope, limit, offset):
            raise ValueError("A stored page has the wrong row count or query.")
    observed, total = projection_groups(blobs, scope)
    verify_group_parity(before, observed)
    if total != manifest["records"] or len(before) != manifest["publisher_count_groups"]:
        raise ValueError("Frozen totals disagree with the capture manifest.")
    return manifest, blobs, before


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("acquire", "verify"))
    parser.add_argument("--scope", type=Path, default=Path("config/analysis.json"))
    parser.add_argument("--raw-dir", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--page-size", type=int, default=PAGE_SIZE)
    parser.add_argument("--ca-file", type=Path)
    args = parser.parse_args()
    try:
        scope = read_monthly_scope(args.scope)
        if args.action == "acquire":
            manifest = acquire(scope, args.raw_dir, args.manifest, args.ca_file, args.page_size)
        else:
            manifest, _, _ = verify_snapshot(scope, args.raw_dir, args.manifest)
    except (OSError, ValueError, KeyError, TypeError, csv.Error) as exc:
        parser.exit(1, f"Source capture held: {exc}\n")
    print(f'{manifest["records"]} records and {len(manifest["assets"])} verified source files.')


if __name__ == "__main__":
    main()
