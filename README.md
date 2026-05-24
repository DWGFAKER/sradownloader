# Universal SRA Downloader

Cross-platform downloader for NCBI/ENA Sequence Read Archive (SRA) data.

## Features

- **Multiple accession types**: Project, Study, Sample, Run List
- **Dual database support**: ENA (European Nucleotide Archive) and NCBI (SRA)
- **Two data sources**: `fastq` (default) or `submitted` (original format)
- **Download methods**: aria2c (multi-connection, resume) or curl (fallback)
- **Cross-platform**: Windows, macOS, Linux
- **GUI included**: tkinter-based graphical interface (no extra deps)
- **Batch processing**: NCBI large projects fetched in 500-run batches
- **Resume support**: aria2c `-c` / curl `-C -`
- **MD5 verification**: optional post-download checksum validation

## Requirements

- **Python 3.10+** (for Python version)
- **PowerShell 5.1+** (for PowerShell version, Windows only)
- **aria2c** (optional but recommended for parallel downloads)
- **curl** (fallback if aria2c unavailable)

## Files

| File | Description |
|------|-------------|
| `download_sra.py` | Main Python CLI script (cross-platform) |
| `download_sra_gui.py` | tkinter GUI wrapper for `download_sra.py` |
| `download_sra.ps1` | PowerShell CLI script (Windows only) |
| `test_download_sra.py` | Python test suite |
| `test_download_sra.ps1` | PowerShell test suite |

## Installation

```bash
git clone <repo-url>
cd sra
# Verify Python version
python --version
```

No Python package dependencies required (uses stdlib only).

## CLI Usage (Python)

### Basic examples

```bash
# ENA Project
python download_sra.py --project PRJEB110936

# NCBI Project
python download_sra.py --project PRJNA257197 --database ncbi

# ENA Study
python download_sra.py --study ERP012128

# NCBI Study
python download_sra.py --study SRP045416 --database ncbi

# ENA Sample
python download_sra.py --sample SAMEA122059347

# NCBI Sample
python download_sra.py --sample SRS908519 --database ncbi

# Run list (multiple runs)
python download_sra.py --runlist ERR16933177,ERR16933178
python download_sra.py --runlist SRR1972917,SRR1972918 --database ncbi
```

### Options

```bash
python download_sra.py --project PRJEB110936 \
  --database ena \
  --source fastq \
  --outdir fastq \
  --manifestdir sra_manifests \
  --parallel 4 \
  --connections 8 \
  --metadata-only \
  --skip-existing \
  --verify-md5 \
  --use-curl \
  --proxy http://proxy.example.com:8080 \
  --aria2c-path /usr/local/bin/aria2c
```

| Option | Default | Description |
|--------|---------|-------------|
| `--project`, `--study`, `--sample`, `--runlist` | (required, mutually exclusive) | Accession value |
| `--database` | `ena` | `ena` or `ncbi` |
| `--source` | `fastq` | `fastq` or `submitted` |
| `--outdir` | `fastq` | Download destination directory |
| `--manifestdir` | `sra_manifests` | Metadata/plan output directory |
| `--parallel` | `4` | aria2c concurrent downloads (`-j`) |
| `--connections` | `8` | aria2c connections per file (`-x`, `-s`) |
| `--metadata-only` | false | Fetch metadata without downloading files |
| `--skip-existing` | false | Skip completed files |
| `--verify-md5` | false | Verify MD5 after download |
| `--use-curl` | false | Force curl instead of aria2c |
| `--proxy` | `""` | HTTP/HTTPS proxy URL |
| `--aria2c-path` | `""` | Custom aria2c executable path |

## GUI Usage (Python)

```bash
python download_sra_gui.py
```

A tkinter window opens with input fields for accession, database selection, and options. Output is displayed in real-time in the log pane.

## CLI Usage (PowerShell)

```powershell
# ENA Project
.\download_sra.ps1 -Project PRJEB110936

# NCBI Project
.\download_sra.ps1 -Project PRJNA257197 -Database ncbi

# Metadata only
.\download_sra.ps1 -Study ERP012128 -MetadataOnly

# With proxy
.\download_sra.ps1 -Project PRJEB110936 -Proxy "http://proxy:8080"
```

| Parameter | Type | Description |
|-----------|------|-------------|
| `-Project`, `-Study`, `-Sample`, `-RunList` | string | Accession (mutually exclusive) |
| `-Database` | `ena`/`ncbi` | Source database |
| `-Source` | `fastq`/`submitted` | File type |
| `-OutDir` | string | Download directory |
| `-ManifestDir` | string | Metadata directory |
| `-Parallel` | int | aria2c parallel jobs |
| `-ConnectionsPerFile` | int | aria2c connections per file |
| `-MetadataOnly` | switch | Metadata without download |
| `-SkipExisting` | switch | Skip existing files |
| `-VerifyMd5` | switch | Verify checksums |
| `-UseCurl` | switch | Force curl fallback |
| `-Aria2Path` | string | Custom aria2c path |
| `-Proxy` | string | Proxy URL |

## Testing

### Python tests

```bash
python test_download_sra.py
```

Runs 8 minimal metadata-only tests (ENA/NCBI × Project/Study/Sample/RunList).

### PowerShell tests

```powershell
.\test_download_sra.ps1
```

## Output Files

For accession `PRJEB110936`:

```
sra_manifests/
  PRJEB110936.read_run.tsv          # Raw ENA/NCBI metadata
  PRJEB110936.sample_metadata.tsv   # Curated sample metadata
  PRJEB110936.fastq.download_plan.tsv  # URLs, filenames, MD5s, sizes
  PRJEB110936.fastq.aria2.txt       # aria2c input file
fastq/
  *.fastq.gz                         # Downloaded sequence files
```

## Architecture Notes

- **ENA**: Uses `filereport` API (`read_run` result); returns TSV
- **NCBI**: Uses E-utilities (`esearch` → `efetch` with `runinfo`); returns CSV
- **Batching**: NCBI efetch uses POST with 500-run batches to avoid URI-too-long
- **Array safety**: Single-record responses are coerced to arrays to prevent `.Count`/`.AddRange` errors

## License

MIT
