#!/usr/bin/env python3
"""Minimal cross-platform tests for download_sra.py."""

import subprocess
import sys
import time
from pathlib import Path

SCRIPT = Path(__file__).with_name("download_sra.py").resolve()

TESTS = [
    ("ENA-Project",  ["--project", "PRJEB110936", "--metadata-only"]),
    ("ENA-Study",    ["--study", "ERP012128", "--metadata-only"]),
    ("ENA-Sample",   ["--sample", "SAMEA122059347", "--metadata-only"]),
    ("ENA-RunList",  ["--runlist", "ERR16933177,ERR16933178", "--metadata-only"]),
    ("NCBI-Project", ["--project", "PRJNA257197", "--database", "ncbi", "--metadata-only"]),
    ("NCBI-Study",   ["--study", "SRP045416", "--database", "ncbi", "--metadata-only"]),
    ("NCBI-Sample",  ["--sample", "SRS908519", "--database", "ncbi", "--metadata-only"]),
    ("NCBI-RunList", ["--runlist", "SRR1972917,SRR1972918", "--database", "ncbi", "--metadata-only"]),
]

results = []
for name, args in TESTS:
    print(f"\n[Test] {name} ...")
    start = time.time()
    try:
        proc = subprocess.run(
            [sys.executable, str(SCRIPT)] + args,
            capture_output=True,
            text=True,
            timeout=120,
        )
        elapsed = round(time.time() - start, 1)
        if proc.returncode == 0:
            print(f"  PASS  ({elapsed}s)")
            stdout_preview = "; ".join(proc.stdout.strip().splitlines()[:5])
            results.append({"Test": name, "Result": "PASS", "Time": elapsed, "Detail": stdout_preview})
        else:
            print(f"  FAIL  ({elapsed}s) ExitCode={proc.returncode}")
            stderr_preview = "; ".join(proc.stderr.strip().splitlines()[:3])
            results.append({"Test": name, "Result": "FAIL", "Time": elapsed, "Detail": stderr_preview})
    except subprocess.TimeoutExpired:
        elapsed = round(time.time() - start, 1)
        print(f"  FAIL  ({elapsed}s) Timeout after 120s")
        results.append({"Test": name, "Result": "FAIL", "Time": elapsed, "Detail": "Timeout after 120s"})
    except Exception as e:
        elapsed = round(time.time() - start, 1)
        print(f"  FAIL  ({elapsed}s) {e}")
        results.append({"Test": name, "Result": "FAIL", "Time": elapsed, "Detail": str(e)})

print("\n" + "=" * 50)
print("           Test Summary                 ")
print("=" * 50)
for r in results:
    status = "PASS" if r["Result"] == "PASS" else "FAIL"
    print(f"{r['Test']:<16} {status:<6} {r['Time']:<6}s  {r['Detail'][:80]}")
