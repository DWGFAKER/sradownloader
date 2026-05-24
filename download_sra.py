#!/usr/bin/env python3
"""Universal SRA downloader. Cross-platform (Windows/macOS/Linux)."""

import argparse
import csv
import hashlib
import io
import os
import platform
import random
import re
import shutil
import string
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

# ------------------------------------------------------------------
# Constants
# ------------------------------------------------------------------
ENA_FILEREPORT_URL = "https://www.ebi.ac.uk/ena/portal/api/filereport"
NCBI_ESEARCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi"
NCBI_EFETCH_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"

ENA_FIELDS = [
    "run_accession", "experiment_accession", "sample_accession", "sample_alias",
    "sample_title", "sample_description", "host_scientific_name", "host_body_site",
    "host_status", "host_sex", "country", "collection_date",
    "library_strategy", "library_source", "instrument_model",
    "submitted_ftp", "submitted_md5", "submitted_bytes",
    "fastq_ftp", "fastq_md5", "fastq_bytes",
]


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------
def safe_filename(name: str) -> str:
    """Replace invalid filesystem characters with underscore."""
    invalid = "<>:\"/\\|?*"
    table = str.maketrans(invalid, "_" * len(invalid))
    return name.translate(table)


def to_https_url(path_or_url: str) -> str:
    """Convert ENA ftp paths to https URLs."""
    v = path_or_url.strip()
    if not v:
        return ""
    if v.startswith("http://") or v.startswith("https://"):
        return v
    if v.startswith("ftp://"):
        return "https://" + v[6:]
    return "https://" + v


def fetch_text(url: str, proxy: str = "", method: str = "GET", data=None, timeout: int = 60) -> str:
    """HTTP GET/POST returning decoded text."""
    req = urllib.request.Request(url, method=method)
    if data and isinstance(data, dict):
        data = urllib.parse.urlencode(data).encode("utf-8")
    if data:
        req.data = data
    handlers = []
    if proxy:
        handlers.append(urllib.request.ProxyHandler({"http": proxy, "https": proxy}))
    opener = urllib.request.build_opener(*handlers)
    with opener.open(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8")


def find_aria2c(custom_path: str = "") -> str | None:
    """Locate aria2c binary on the system."""
    if custom_path and Path(custom_path).exists():
        return custom_path
    # PATH lookup
    found = shutil.which("aria2c")
    if found:
        return found
    # Platform-specific candidates
    home = Path.home()
    candidates = [
        home / "tools" / "aria2" / "aria2c.exe",
        home / "tools" / "aria2" / "aria2c",
        home / "scoop" / "shims" / "aria2c.exe",
        home / ".local" / "bin" / "aria2c",
        Path("/usr/bin/aria2c"),
        Path("/usr/local/bin/aria2c"),
        Path("/opt/homebrew/bin/aria2c"),
        Path("C:/ProgramData/chocolatey/bin/aria2c.exe"),
    ]
    # WinGet wildcard (Windows only)
    if platform.system() == "Windows":
        localappdata = os.environ.get("LOCALAPPDATA", "")
        if localappdata:
            winget_base = Path(localappdata) / "Microsoft" / "WinGet" / "Packages"
            if winget_base.exists():
                for sub in winget_base.glob("*aria2*"):
                    for exe in sub.rglob("aria2c.exe"):
                        candidates.append(exe)
    for c in candidates:
        if c and c.exists():
            return str(c)
    return None


def parse_delimited(text: str, delimiter: str = "\t") -> list[dict]:
    """Parse delimited text (TSV/CSV) into list of dicts."""
    if not text.strip():
        return []
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    return list(reader)


def write_tsv(path: str, rows: list[dict], fieldnames: list[str] | None = None):
    """Write list of dicts to TSV."""
    if not rows:
        Path(path).write_text("", encoding="utf-8")
        return
    if fieldnames is None:
        fieldnames = list(rows[0].keys())
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, delimiter="\t", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


# ------------------------------------------------------------------
# ENA
# ------------------------------------------------------------------
def ena_filereport_url(accession: str) -> str:
    fields = ",".join(ENA_FIELDS)
    enc = urllib.parse.quote(accession, safe="")
    return f"{ENA_FILEREPORT_URL}?accession={enc}&result=read_run&fields={fields}&format=tsv&download=false"


def fetch_ena(accession: str, proxy: str = "") -> list[dict]:
    url = ena_filereport_url(accession)
    text = fetch_text(url, proxy=proxy, timeout=30)
    return parse_delimited(text)


def fetch_ena_runlist(runlist: str, proxy: str = "") -> list[dict]:
    ids = [s.strip() for s in runlist.split(",") if s.strip()]
    all_rows: list[dict] = []
    for rid in ids:
        print(f"  Fetching ENA manifest for run {rid}")
        rows = fetch_ena(rid, proxy=proxy)
        if rows:
            all_rows.extend(rows)
    return all_rows


# ------------------------------------------------------------------
# NCBI
# ------------------------------------------------------------------
def ncbi_esearch_url(accession: str, query_type: str) -> str:
    if query_type == "project":
        term = f"{accession}[bioproject]"
    elif query_type == "run":
        ids = [s.strip() for s in accession.split(",") if s.strip()]
        term = " OR ".join(ids)
    else:
        term = accession
    enc = urllib.parse.quote(term, safe="")
    return f"{NCBI_ESEARCH_URL}?db=sra&term={enc}&retmode=json&retmax=100000"


def ncbi_efetch_body(ids: list[str]) -> dict:
    return {"db": "sra", "id": ",".join(ids), "rettype": "runinfo", "retmode": "text"}


def fetch_ncbi_run_table(accession: str, query_type: str, proxy: str = "") -> list[dict]:
    search_url = ncbi_esearch_url(accession, query_type)
    print(f"NCBI esearch: {search_url}")
    search_resp = fetch_text(search_url, proxy=proxy, timeout=30)
    import json
    data = json.loads(search_resp)
    idlist = data.get("esearchresult", {}).get("idlist", [])
    if not idlist:
        raise RuntimeError(f"No SRA runs found in NCBI for accession: {accession}")
    print(f"Found {len(idlist)} NCBI SRA ids")

    all_rows: list[dict] = []
    batch_size = 500
    for i in range(0, len(idlist), batch_size):
        batch = idlist[i : i + batch_size]
        body = ncbi_efetch_body(batch)
        print(f"NCBI efetch batch {i // batch_size + 1}: {len(batch)} ids")
        text = fetch_text(NCBI_EFETCH_URL, proxy=proxy, method="POST", data=body, timeout=60)
        rows = parse_delimited(text, delimiter=",")
        if rows:
            all_rows.extend(rows)
        if i + batch_size < len(idlist):
            time.sleep(1)
    return all_rows


# ------------------------------------------------------------------
# Plan builders
# ------------------------------------------------------------------
def build_ncbi_plan(rows: list[dict], source: str) -> list[dict]:
    plan: list[dict] = []
    for row in rows:
        run_acc = row.get("Run", "")
        urls: list[str] = []
        if source == "submitted":
            raw = row.get("submitted_ftp", "")
            if raw:
                urls = [u.strip() for u in raw.split(";") if u.strip()]
        else:
            for key in ("download_path", "download path"):
                raw = row.get(key, "")
                if raw:
                    urls = [u.strip() for u in raw.split(";") if u.strip()]
                    break
        for i, url in enumerate(urls):
            url = to_https_url(url)
            parsed = urllib.parse.urlparse(url)
            leaf = os.path.basename(urllib.parse.unquote(parsed.path))
            safe = safe_filename(leaf)
            if source == "submitted" and not safe.startswith(run_acc):
                safe = f"{run_acc}_{safe}"
            plan.append({
                "run_accession": run_acc,
                "experiment_accession": row.get("Experiment", ""),
                "sample_accession": row.get("Sample", ""),
                "sample_alias": row.get("LibraryName", ""),
                "host_body_site": "",
                "url": url,
                "file": safe,
                "md5": "",
                "bytes": "",
            })
    return plan


def build_ena_plan(rows: list[dict], source: str) -> list[dict]:
    url_field = "submitted_ftp" if source == "submitted" else "fastq_ftp"
    md5_field = "submitted_md5" if source == "submitted" else "fastq_md5"
    bytes_field = "submitted_bytes" if source == "submitted" else "fastq_bytes"
    plan: list[dict] = []
    for row in rows:
        raw_urls = row.get(url_field, "")
        if not raw_urls:
            continue
        urls = [u.strip() for u in raw_urls.split(";") if u.strip()]
        md5s = [m.strip() for m in row.get(md5_field, "").split(";") if m.strip()]
        sizes = [s.strip() for s in row.get(bytes_field, "").split(";") if s.strip()]
        for i, url in enumerate(urls):
            url = to_https_url(url)
            parsed = urllib.parse.urlparse(url)
            leaf = urllib.parse.unquote(os.path.basename(parsed.path))
            if source == "submitted":
                file_name = safe_filename(f"{row.get('run_accession', '')}_{leaf}")
            else:
                file_name = safe_filename(leaf)
            plan.append({
                "run_accession": row.get("run_accession", ""),
                "experiment_accession": row.get("experiment_accession", ""),
                "sample_accession": row.get("sample_accession", ""),
                "sample_alias": row.get("sample_alias", ""),
                "host_body_site": row.get("host_body_site", ""),
                "url": url,
                "file": file_name,
                "md5": md5s[i] if i < len(md5s) else "",
                "bytes": sizes[i] if i < len(sizes) else "",
            })
    return plan


# ------------------------------------------------------------------
# Download helpers
# ------------------------------------------------------------------
def total_bytes(plan: list[dict]) -> int:
    total = 0
    for item in plan:
        b = item.get("bytes", "")
        if isinstance(b, str) and re.fullmatch(r"\d+", b):
            total += int(b)
    return total


def is_complete(path: str, expected: str) -> bool:
    if not expected or not re.fullmatch(r"\d+", expected):
        return False
    try:
        return os.path.getsize(path) == int(expected)
    except OSError:
        return False


def build_aria_input(plan: list[dict], out_path: str, verify_md5: bool = False):
    lines: list[str] = []
    for item in plan:
        lines.append(item["url"])
        lines.append(f"  out={item['file']}")
        if verify_md5 and item.get("md5"):
            lines.append(f"  checksum=md5={item['md5']}")
    Path(out_path).write_text("\n".join(lines) + "\n", encoding="utf-8")


def download_aria2c(
    aria_path: str,
    aria_input: str,
    out_dir: str,
    parallel: int,
    conn_per_file: int,
    skip_existing: bool,
    proxy: str,
):
    cmd = [
        aria_path,
        "-c",
        "-x", str(conn_per_file),
        "-s", str(conn_per_file),
        "-j", str(parallel),
        "--max-tries=0",
        "--retry-wait=10",
        "--timeout=60",
        "--connect-timeout=30",
        "--file-allocation=none",
        "--auto-file-renaming=false",
        "--allow-overwrite=true",
        "-d", out_dir,
        "-i", aria_input,
    ]
    if skip_existing:
        cmd.append("--conditional-get=true")
    if proxy:
        cmd.append(f"--all-proxy={proxy}")
    print(f"Running: {' '.join(cmd)}")
    subprocess.run(cmd, check=True)


def download_curl(
    plan: list[dict],
    out_dir: str,
    skip_existing: bool,
    proxy: str,
):
    for item in plan:
        target = os.path.join(out_dir, item["file"])
        if skip_existing and os.path.exists(target):
            print(f"Skip existing: {item['file']}")
            continue
        if is_complete(target, item.get("bytes", "")):
            print(f"Already complete: {item['file']}")
            continue
        print(f"Downloading: {item['file']}")
        cmd = [
            "curl", "-L", "-C", "-",
            "--retry", "20",
            "--retry-delay", "10",
            "--fail",
            "--output", target,
        ]
        if proxy:
            cmd.extend(["--proxy", proxy])
        cmd.append(item["url"])
        subprocess.run(cmd, check=True)


def verify_md5(plan: list[dict], out_dir: str):
    print("Verifying MD5 checksums.")
    for item in plan:
        expected = item.get("md5", "")
        if not expected:
            print(f"Warning: No MD5 available: {item['file']}")
            continue
        target = os.path.join(out_dir, item["file"])
        if not os.path.exists(target):
            raise FileNotFoundError(f"Downloaded file missing: {target}")
        actual = hashlib.md5(Path(target).read_bytes()).hexdigest().lower()
        if actual != expected.lower():
            raise ValueError(f"MD5 mismatch: {item['file']} expected={expected} actual={actual}")
    print("MD5 verification passed.")


# ------------------------------------------------------------------
# Main
# ------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Universal SRA downloader")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--project", help="Project accession (e.g. PRJEB110936)")
    group.add_argument("--study", help="Study accession (e.g. ERP012128)")
    group.add_argument("--sample", help="Sample accession (e.g. SAMEA122059347)")
    group.add_argument("--runlist", help="Comma-separated run accessions")

    parser.add_argument("--source", choices=["submitted", "fastq"], default="fastq")
    parser.add_argument("--database", choices=["ena", "ncbi"], default="ena")
    parser.add_argument("--outdir", default="fastq")
    parser.add_argument("--manifestdir", default="sra_manifests")
    parser.add_argument("--parallel", type=int, default=4)
    parser.add_argument("--connections", type=int, default=8)
    parser.add_argument("--use-curl", action="store_true")
    parser.add_argument("--verify-md5", action="store_true")
    parser.add_argument("--metadata-only", action="store_true")
    parser.add_argument("--skip-existing", action="store_true")
    parser.add_argument("--aria2c-path", default="")
    parser.add_argument("--proxy", default="")
    args = parser.parse_args()

    # Resolve accession + query type
    if args.project:
        primary_acc = args.project
        query_type = "project"
    elif args.study:
        primary_acc = args.study
        query_type = "study"
    elif args.sample:
        primary_acc = args.sample
        query_type = "sample"
    else:
        primary_acc = args.runlist
        query_type = "run"

    manifest_dir = Path(args.manifestdir)
    manifest_dir.mkdir(parents=True, exist_ok=True)

    manifest_prefix = f"runlist_{random.randint(100000, 999999)}" if args.runlist else primary_acc
    manifest_path = manifest_dir / f"{manifest_prefix}.read_run.tsv"
    metadata_path = manifest_dir / f"{manifest_prefix}.sample_metadata.tsv"
    download_plan = manifest_dir / f"{manifest_prefix}.{args.source}.download_plan.tsv"
    aria_input_path = manifest_dir / f"{manifest_prefix}.{args.source}.aria2.txt"

    # Fetch metadata
    rows: list[dict] = []
    if args.database == "ena":
        if args.runlist:
            rows = fetch_ena_runlist(args.runlist, proxy=args.proxy)
            if rows:
                write_tsv(str(manifest_path), rows)
        else:
            print(f"Fetching ENA manifest for {primary_acc} ({query_type})")
            rows = fetch_ena(primary_acc, proxy=args.proxy)
            if rows:
                write_tsv(str(manifest_path), rows)
    else:
        print(f"Fetching NCBI SRA metadata for {primary_acc} ({query_type})")
        rows = fetch_ncbi_run_table(primary_acc, query_type, proxy=args.proxy)
        if rows:
            write_tsv(str(manifest_path), rows)

    if not rows:
        raise RuntimeError(f"No read_run records found for accession: {primary_acc}")

    # Build plan
    if args.database == "ena":
        plan = build_ena_plan(rows, args.source)
        meta_fields = [
            "run_accession", "experiment_accession", "sample_accession", "sample_alias",
            "sample_title", "sample_description", "host_scientific_name", "host_body_site",
            "host_status", "host_sex", "country", "collection_date",
            "library_strategy", "library_source", "instrument_model",
        ]
        write_tsv(str(metadata_path), rows, fieldnames=meta_fields)
    else:
        plan = build_ncbi_plan(rows, args.source)
        write_tsv(str(metadata_path), rows)

    if not plan:
        raise RuntimeError(f"No downloadable files found for {primary_acc} with source: {args.source}")

    write_tsv(str(download_plan), plan)
    build_aria_input(plan, str(aria_input_path), verify_md5=args.verify_md5)

    total_b = total_bytes(plan)
    total_gib = round(total_b / (1024 ** 3), 2)

    print(f"Runs: {len(rows)}")
    print(f"Files: {len(plan)}")
    print(f"Source: {args.source}")
    print(f"Database: {args.database}")
    print(f"Estimated size: {total_gib} GiB")
    print(f"Metadata: {metadata_path}")
    print(f"Download plan: {download_plan}")

    if args.metadata_only:
        print("MetadataOnly enabled; no downloads started.")
        sys.exit(0)

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    # Download
    aria_path = find_aria2c(args.aria2c_path)
    if aria_path and not args.use_curl:
        print(f"Using aria2c: {aria_path}")
        download_aria2c(
            aria_path, str(aria_input_path), str(outdir),
            args.parallel, args.connections, args.skip_existing, args.proxy,
        )
    else:
        print("Using curl with resume enabled.")
        download_curl(plan, str(outdir), args.skip_existing, args.proxy)

    # Verify
    if args.verify_md5:
        verify_md5(plan, str(outdir))

    print("Download complete.")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)
