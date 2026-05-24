param(
    [string]$Project = "PRJEB110936",
    [ValidateSet("submitted", "fastq")]
    [string]$Source = "submitted",
    [string]$OutDir = "fastq",
    [string]$ManifestDir = "ena_manifests",
    [int]$Parallel = 2,
    [int]$ConnectionsPerFile = 8,
    [switch]$UseCurl,
    [switch]$VerifyMd5,
    [switch]$MetadataOnly
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
Set-StrictMode -Version 2.0

function Convert-ToHttpsUrl {
    param([string]$PathOrUrl)

    $value = $PathOrUrl.Trim()
    if (-not $value) {
        return ""
    }

    if ($value.StartsWith("https://") -or $value.StartsWith("http://")) {
        return $value
    }

    if ($value.StartsWith("ftp://")) {
        return "https://$($value.Substring(6))"
    }

    return "https://$value"
}

function New-SafeFileName {
    param([string]$Name)

    $safe = $Name
    foreach ($char in [System.IO.Path]::GetInvalidFileNameChars()) {
        $safe = $safe.Replace([string]$char, "_")
    }
    return $safe
}

function Get-TotalBytes {
    param([object[]]$Plan)

    [int64]$total = 0
    foreach ($item in $Plan) {
        if ($item.bytes -and $item.bytes -match "^\d+$") {
            $total += [int64]$item.bytes
        }
    }
    return $total
}

function Test-CompleteFile {
    param(
        [string]$Path,
        [string]$ExpectedBytes
    )

    if (-not (Test-Path -LiteralPath $Path)) {
        return $false
    }

    if (-not $ExpectedBytes -or $ExpectedBytes -notmatch "^\d+$") {
        return $false
    }

    $actualBytes = (Get-Item -LiteralPath $Path).Length
    return ($actualBytes -eq [int64]$ExpectedBytes)
}

New-Item -ItemType Directory -Force -Path $ManifestDir | Out-Null

$metadataFields = @(
    "run_accession",
    "experiment_accession",
    "sample_accession",
    "sample_alias",
    "sample_title",
    "sample_description",
    "host_scientific_name",
    "host_body_site",
    "host_status",
    "host_sex",
    "country",
    "collection_date",
    "library_strategy",
    "library_source",
    "instrument_model",
    "submitted_ftp",
    "submitted_md5",
    "submitted_bytes",
    "fastq_ftp",
    "fastq_md5",
    "fastq_bytes"
)

$encodedProject = [System.Uri]::EscapeDataString($Project)
$fields = $metadataFields -join ","
$apiUrl = "https://www.ebi.ac.uk/ena/portal/api/filereport?accession=$encodedProject&result=read_run&fields=$fields&format=tsv&download=false"

$manifestPath = Join-Path $ManifestDir "$Project.read_run.tsv"
$metadataPath = Join-Path $ManifestDir "$Project.sample_metadata.tsv"
$downloadPlanPath = Join-Path $ManifestDir "$Project.$Source.download_plan.tsv"
$ariaInputPath = Join-Path $ManifestDir "$Project.$Source.aria2.txt"

Write-Host "Fetching ENA manifest for $Project"
Invoke-WebRequest -Uri $apiUrl -OutFile $manifestPath

$rows = @(Import-Csv -Delimiter "`t" -Path $manifestPath)
if ($rows.Count -eq 0) {
    throw "No read_run records found for accession: $Project"
}

$rows |
    Select-Object run_accession, experiment_accession, sample_accession, sample_alias, sample_title, sample_description, host_scientific_name, host_body_site, host_status, host_sex, country, collection_date, library_strategy, library_source, instrument_model |
    Export-Csv -Delimiter "`t" -NoTypeInformation -Path $metadataPath

if ($Source -eq "submitted") {
    $urlField = "submitted_ftp"
    $md5Field = "submitted_md5"
    $bytesField = "submitted_bytes"
}
else {
    $urlField = "fastq_ftp"
    $md5Field = "fastq_md5"
    $bytesField = "fastq_bytes"
}

$plan = New-Object System.Collections.Generic.List[object]

foreach ($row in $rows) {
    if (-not $row.$urlField) {
        throw "Missing $urlField for run $($row.run_accession)"
    }

    $urls = @($row.$urlField -split ";" | Where-Object { $_.Trim() })
    $md5s = @()
    $sizes = @()

    if ($row.$md5Field) {
        $md5s = @($row.$md5Field -split ";")
    }
    if ($row.$bytesField) {
        $sizes = @($row.$bytesField -split ";")
    }

    for ($i = 0; $i -lt $urls.Count; $i++) {
        $url = Convert-ToHttpsUrl $urls[$i]
        $uri = [System.Uri]$url
        $leafName = [System.Uri]::UnescapeDataString([System.IO.Path]::GetFileName($uri.AbsolutePath))

        if ($Source -eq "submitted") {
            $fileName = New-SafeFileName "$($row.run_accession)_$leafName"
        }
        else {
            $fileName = New-SafeFileName $leafName
        }

        $plan.Add([pscustomobject]@{
            run_accession       = $row.run_accession
            experiment_accession = $row.experiment_accession
            sample_accession    = $row.sample_accession
            sample_alias        = $row.sample_alias
            host_body_site      = $row.host_body_site
            url                 = $url
            file                = $fileName
            md5                 = if ($i -lt $md5s.Count) { $md5s[$i].Trim() } else { "" }
            bytes               = if ($i -lt $sizes.Count) { $sizes[$i].Trim() } else { "" }
        }) | Out-Null
    }
}

$planArray = @($plan.ToArray())
if ($planArray.Count -eq 0) {
    throw "No downloadable files found for $Project with source: $Source"
}

$planArray | Export-Csv -Delimiter "`t" -NoTypeInformation -Path $downloadPlanPath

$ariaLines = New-Object System.Collections.Generic.List[string]
foreach ($item in $planArray) {
    $ariaLines.Add($item.url) | Out-Null
    $ariaLines.Add("  out=$($item.file)") | Out-Null
    if ($VerifyMd5 -and $item.md5) {
        $ariaLines.Add("  checksum=md5=$($item.md5)") | Out-Null
    }
}
Set-Content -Path $ariaInputPath -Value $ariaLines -Encoding ASCII

$totalBytes = Get-TotalBytes $planArray
$totalGiB = [math]::Round($totalBytes / 1GB, 2)

Write-Host "Runs: $($rows.Count)"
Write-Host "Files: $($planArray.Count)"
Write-Host "Source: $Source"
Write-Host "Estimated size: $totalGiB GiB"
Write-Host "Metadata: $metadataPath"
Write-Host "Download plan: $downloadPlanPath"

if ($MetadataOnly) {
    Write-Host "MetadataOnly enabled; no downloads started."
    exit 0
}

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

$aria = Get-Command aria2c -ErrorAction SilentlyContinue
$ariaPath = if ($aria) { $aria.Source } else { "" }
if (-not $aria) {
    $userAriaPath = Join-Path $env:USERPROFILE "tools\aria2\aria2c.exe"
    if (Test-Path -LiteralPath $userAriaPath) {
        $ariaPath = $userAriaPath
    }
}

if ($ariaPath -and -not $UseCurl) {
    Write-Host "Using aria2c with resume enabled."
    $ariaArgs = @(
        "-c",
        "-x", "$ConnectionsPerFile",
        "-s", "$ConnectionsPerFile",
        "-j", "$Parallel",
        "--max-tries=0",
        "--retry-wait=10",
        "--timeout=60",
        "--connect-timeout=30",
        "--file-allocation=none",
        "--auto-file-renaming=false",
        "--allow-overwrite=true",
        "-d", $OutDir,
        "-i", $ariaInputPath
    )
    & $ariaPath @ariaArgs
    if ($LASTEXITCODE -ne 0) {
        throw "aria2c failed with exit code $LASTEXITCODE"
    }
}
else {
    Write-Host "Using curl.exe with resume enabled."
    foreach ($item in $planArray) {
        $target = Join-Path $OutDir $item.file
        if (Test-CompleteFile -Path $target -ExpectedBytes $item.bytes) {
            Write-Host "Already complete: $($item.file)"
            continue
        }

        Write-Host "Downloading: $($item.file)"
        $curlArgs = @(
            "-L",
            "-C", "-",
            "--retry", "20",
            "--retry-delay", "10",
            "--fail",
            "--output", $target,
            $item.url
        )
        & curl.exe @curlArgs
        if ($LASTEXITCODE -ne 0) {
            throw "curl.exe failed for $($item.url) with exit code $LASTEXITCODE"
        }
    }
}

if ($VerifyMd5) {
    Write-Host "Verifying MD5 checksums."
    foreach ($item in $planArray) {
        if (-not $item.md5) {
            Write-Warning "No MD5 available: $($item.file)"
            continue
        }

        $target = Join-Path $OutDir $item.file
        if (-not (Test-Path -LiteralPath $target)) {
            throw "Downloaded file missing: $target"
        }

        $actual = (Get-FileHash -Algorithm MD5 -LiteralPath $target).Hash.ToLowerInvariant()
        $expected = $item.md5.ToLowerInvariant()
        if ($actual -ne $expected) {
            throw "MD5 mismatch: $($item.file)"
        }
    }
    Write-Host "MD5 verification passed."
}

Write-Host "Download complete."
