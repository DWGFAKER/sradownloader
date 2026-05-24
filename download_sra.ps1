[CmdletBinding()]
param(
    [Parameter(Mandatory, ParameterSetName = "ByProject")]
    [string]$Project,

    [Parameter(Mandatory, ParameterSetName = "ByRunList")]
    [string]$RunList,

    [Parameter(Mandatory, ParameterSetName = "ByStudy")]
    [string]$Study,

    [Parameter(Mandatory, ParameterSetName = "BySample")]
    [string]$Sample,

    [ValidateSet("submitted", "fastq")]
    [string]$Source = "fastq",

    [ValidateSet("ena", "ncbi")]
    [string]$Database = "ena",

    [string]$OutDir = "fastq",
    [string]$ManifestDir = "sra_manifests",
    [int]$Parallel = 4,
    [int]$ConnectionsPerFile = 8,
    [switch]$UseCurl,
    [switch]$VerifyMd5,
    [switch]$MetadataOnly,
    [switch]$SkipExisting,
    [string]$Aria2Path = "",
    [string]$Proxy = ""
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
Set-StrictMode -Version 2.0

function Convert-ToHttpsUrl {
    param([string]$PathOrUrl)

    $value = $PathOrUrl.Trim()
    if (-not $value) { return "" }
    if ($value.StartsWith("https://") -or $value.StartsWith("http://")) { return $value }
    if ($value.StartsWith("ftp://")) { return "https://$($value.Substring(6))" }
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
    param([string]$Path, [string]$ExpectedBytes)
    if (-not (Test-Path -LiteralPath $Path)) { return $false }
    if (-not $ExpectedBytes -or $ExpectedBytes -notmatch "^\d+$") { return $false }
    $actualBytes = (Get-Item -LiteralPath $Path).Length
    return ($actualBytes -eq [int64]$ExpectedBytes)
}

function Get-Aria2cPath {
    param([string]$CustomPath)
    if ($CustomPath -and (Test-Path -LiteralPath $CustomPath)) {
        return $CustomPath
    }
    $aria = Get-Command aria2c -ErrorAction SilentlyContinue
    if ($aria) { return $aria.Source }
    $candidates = @(
        (Join-Path $env:USERPROFILE "tools\aria2\aria2c.exe"),
        (Join-Path $env:USERPROFILE "scoop\shims\aria2c.exe"),
        (Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Packages\*aria2*\aria2c.exe"),
        "C:\ProgramData\chocolatey\bin\aria2c.exe",
        "/usr/bin/aria2c",
        "/usr/local/bin/aria2c"
    )
    foreach ($c in $candidates) {
        $found = Get-Item $c -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($found) { return $found.FullName }
    }
    return $null
}

function Invoke-EnaFilereport {
    param([string]$Accession)
    $fields = @(
        "run_accession", "experiment_accession", "sample_accession", "sample_alias",
        "sample_title", "sample_description", "host_scientific_name", "host_body_site",
        "host_status", "host_sex", "country", "collection_date",
        "library_strategy", "library_source", "instrument_model",
        "submitted_ftp", "submitted_md5", "submitted_bytes",
        "fastq_ftp", "fastq_md5", "fastq_bytes"
    ) -join ","
    $enc = [System.Uri]::EscapeDataString($Accession)
    return "https://www.ebi.ac.uk/ena/portal/api/filereport?accession=$enc&result=read_run&fields=$fields&format=tsv&download=false"
}

function Invoke-NcbiEsearch {
    param([string]$Accession, [string]$QueryType)
    if ($QueryType -eq "project") {
        $term = "$Accession[bioproject]"
    }
    elseif ($QueryType -eq "run") {
        $ids = $Accession -split "," | ForEach-Object { $_.Trim() } | Where-Object { $_ }
        $term = $ids -join " OR "
    }
    else {
        $term = $Accession
    }
    $enc = [System.Uri]::EscapeDataString($term)
    return "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?db=sra&term=$enc&retmode=json&retmax=100000"
}

function Invoke-NcbiEfetch {
    param([string[]]$Ids)
    $url = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
    $body = @{ db = "sra"; id = ($Ids -join ","); rettype = "runinfo"; retmode = "text" }
    return @{ Url = $url; Body = $body }
}

function Get-NcbiRunTable {
    param([string]$Accession, [string]$QueryType)
    $searchUrl = Invoke-NcbiEsearch -Accession $Accession -QueryType $QueryType
    Write-Verbose "NCBI esearch: $searchUrl"
    $searchResp = Invoke-WebRequest -Uri $searchUrl -UseBasicParsing | ConvertFrom-Json
    $idList = @($searchResp.esearchresult.idlist)
    if (-not $idList -or $idList.Count -eq 0) {
        throw "No SRA runs found in NCBI for accession: $Accession"
    }
    Write-Verbose "Found $($idList.Count) NCBI SRA ids"

    $allRows = New-Object System.Collections.Generic.List[object]
    $batchSize = 500
    for ($i = 0; $i -lt $idList.Count; $i += $batchSize) {
        $batch = $idList[$i..([Math]::Min($i + $batchSize - 1, $idList.Count - 1))]
        $fetch = Invoke-NcbiEfetch -Ids $batch
        Write-Verbose "NCBI efetch batch $($i / $batchSize + 1): $($batch.Count) ids"
        $fetchResp = Invoke-WebRequest -Uri $fetch.Url -Method Post -Body $fetch.Body -UseBasicParsing
        $batchRows = @($fetchResp.Content | ConvertFrom-Csv)
        if ($batchRows) { $allRows.AddRange($batchRows) }
        if ($i + $batchSize -lt $idList.Count) { Start-Sleep -Seconds 1 }
    }
    return @($allRows.ToArray())
}

function Convert-NcbiRowsToPlan {
    param([array]$Rows, [string]$Source)
    $plan = New-Object System.Collections.Generic.List[object]
    foreach ($row in $Rows) {
        $runAcc = $row.Run
        $urls = @()
        $md5s = @()
        $bytes = @()
        if ($Source -eq "submitted") {
            if ($row.submitted_ftp) {
                $urls = @($row.submitted_ftp -split ";" | ForEach-Object { $_.Trim() } | Where-Object { $_ })
            }
        }
        else {
            if ($row.download_path) {
                $urls = @($row.download_path -split ";" | ForEach-Object { $_.Trim() } | Where-Object { $_ })
            }
            elseif ($row.'download path') {
                $urls = @($row.'download path' -split ";" | ForEach-Object { $_.Trim() } | Where-Object { $_ })
            }
        }
        for ($i = 0; $i -lt $urls.Count; $i++) {
            $url = Convert-ToHttpsUrl $urls[$i]
            $uri = [System.Uri]$url
            $leafName = [System.IO.Path]::GetFileName($uri.AbsolutePath)
            $safeName = New-SafeFileName $leafName
            if ($Source -eq "submitted" -and $safeName -notlike "$runAcc*") {
                $safeName = "$runAcc`_`$safeName"
            }
            $plan.Add([pscustomobject]@{
                run_accession       = $runAcc
                experiment_accession = $row.Experiment
                sample_accession    = $row.Sample
                sample_alias        = $row.LibraryName
                host_body_site      = ""
                url                 = $url
                file                = $safeName
                md5                 = if ($i -lt $md5s.Count) { $md5s[$i].Trim() } else { "" }
                bytes               = if ($i -lt $bytes.Count) { $bytes[$i].Trim() } else { "" }
            }) | Out-Null
        }
    }
    return @($plan.ToArray())
}

function Convert-EnaRowsToPlan {
    param([array]$Rows, [string]$Source)
    $urlField = if ($Source -eq "submitted") { "submitted_ftp" } else { "fastq_ftp" }
    $md5Field = if ($Source -eq "submitted") { "submitted_md5" } else { "fastq_md5" }
    $bytesField = if ($Source -eq "submitted") { "submitted_bytes" } else { "fastq_bytes" }
    $plan = New-Object System.Collections.Generic.List[object]
    foreach ($row in $Rows) {
        if (-not $row.$urlField) { continue }
        $urls = @($row.$urlField -split ";" | ForEach-Object { $_.Trim() } | Where-Object { $_ })
        $md5s = @()
        $sizes = @()
        if ($row.$md5Field) { $md5s = @($row.$md5Field -split ";") }
        if ($row.$bytesField) { $sizes = @($row.$bytesField -split ";") }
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
    return @($plan.ToArray())
}

# ------------------------------------------------------------------
# Resolve primary accession
# ------------------------------------------------------------------
$primaryAcc = ""
$queryType = ""
if ($PSCmdlet.ParameterSetName -eq "ByProject") {
    $primaryAcc = $Project
    $queryType = "project"
}
elseif ($PSCmdlet.ParameterSetName -eq "ByStudy") {
    $primaryAcc = $Study
    $queryType = "study"
}
elseif ($PSCmdlet.ParameterSetName -eq "BySample") {
    $primaryAcc = $Sample
    $queryType = "sample"
}
elseif ($PSCmdlet.ParameterSetName -eq "ByRunList") {
    $primaryAcc = $RunList
    $queryType = "run"
}

New-Item -ItemType Directory -Force -Path $ManifestDir | Out-Null

$manifestPrefix = if ($PSCmdlet.ParameterSetName -eq "ByRunList") { "runlist_$(Get-Random)" } else { $primaryAcc }
$manifestPath   = Join-Path $ManifestDir "$manifestPrefix.read_run.tsv"
$metadataPath   = Join-Path $ManifestDir "$manifestPrefix.sample_metadata.tsv"
$downloadPlan   = Join-Path $ManifestDir "$manifestPrefix.$Source.download_plan.tsv"
$ariaInputPath  = Join-Path $ManifestDir "$manifestPrefix.$Source.aria2.txt"

# ------------------------------------------------------------------
# Fetch metadata
# ------------------------------------------------------------------
[array]$rows = @()
if ($Database -eq "ena") {
    if ($PSCmdlet.ParameterSetName -eq "ByRunList") {
        $runIds = $RunList -split "," | ForEach-Object { $_.Trim() } | Where-Object { $_ }
        $allRows = New-Object System.Collections.Generic.List[object]
        foreach ($id in $runIds) {
            $apiUrl = Invoke-EnaFilereport -Accession $id
            Write-Host "  Fetching ENA manifest for run $id"
            $tmpFile = [System.IO.Path]::GetTempFileName()
            $iwrArgs = @{ Uri = $apiUrl; OutFile = $tmpFile }
            if ($Proxy) { $iwrArgs["Proxy"] = $Proxy }
            Invoke-WebRequest @iwrArgs
            $batchRows = @(Import-Csv -Delimiter "`t" -Path $tmpFile)
            if ($batchRows) { $allRows.AddRange($batchRows) }
            Remove-Item -Path $tmpFile -ErrorAction SilentlyContinue
        }
        $rows = $allRows.ToArray()
        if ($rows) { $rows | Export-Csv -Delimiter "`t" -NoTypeInformation -Path $manifestPath }
    }
    else {
        $apiUrl = Invoke-EnaFilereport -Accession $primaryAcc
        Write-Host "Fetching ENA manifest for $primaryAcc ($queryType)"
        $iwrArgs = @{ Uri = $apiUrl; OutFile = $manifestPath }
        if ($Proxy) { $iwrArgs["Proxy"] = $Proxy }
        Invoke-WebRequest @iwrArgs
        $rows = @(Import-Csv -Delimiter "`t" -Path $manifestPath)
    }
}
else {
    Write-Host "Fetching NCBI SRA metadata for $primaryAcc ($queryType)"
    $rows = @(Get-NcbiRunTable -Accession $primaryAcc -QueryType $queryType)
    if ($rows) { $rows | Export-Csv -Delimiter "`t" -NoTypeInformation -Path $manifestPath }
}

if ($rows.Count -eq 0) {
    throw "No read_run records found for accession: $primaryAcc"
}

# ------------------------------------------------------------------
# Build download plan
# ------------------------------------------------------------------
if ($Database -eq "ena") {
    $planArray = @(Convert-EnaRowsToPlan -Rows $rows -Source $Source)
    $rows | Select-Object run_accession, experiment_accession, sample_accession, sample_alias, sample_title, sample_description,
        host_scientific_name, host_body_site, host_status, host_sex, country, collection_date,
        library_strategy, library_source, instrument_model |
        Export-Csv -Delimiter "`t" -NoTypeInformation -Path $metadataPath
}
else {
    $planArray = @(Convert-NcbiRowsToPlan -Rows $rows -Source $Source)
    $rows | Export-Csv -Delimiter "`t" -NoTypeInformation -Path $metadataPath
}

if ($planArray.Count -eq 0) {
    throw "No downloadable files found for $primaryAcc with source: $Source"
}

$planArray | Export-Csv -Delimiter "`t" -NoTypeInformation -Path $downloadPlan

# ------------------------------------------------------------------
# Build aria2c input file
# ------------------------------------------------------------------
$ariaLines = New-Object System.Collections.Generic.List[string]
foreach ($item in $planArray) {
    $ariaLines.Add($item.url) | Out-Null
    $ariaLines.Add("  out=$($item.file)") | Out-Null
    if ($VerifyMd5 -and $item.md5) {
        $ariaLines.Add("  checksum=md5=$($item.md5)") | Out-Null
    }
}
Set-Content -Path $ariaInputPath -Value $ariaLines -Encoding ASCII

# ------------------------------------------------------------------
# Summary
# ------------------------------------------------------------------
$totalBytes = Get-TotalBytes $planArray
$totalGiB = [math]::Round($totalBytes / 1GB, 2)

Write-Host "Runs: $($rows.Count)"
Write-Host "Files: $($planArray.Count)"
Write-Host "Source: $Source"
Write-Host "Database: $Database"
Write-Host "Estimated size: $totalGiB GiB"
Write-Host "Metadata: $metadataPath"
Write-Host "Download plan: $downloadPlan"

if ($MetadataOnly) {
    Write-Host "MetadataOnly enabled; no downloads started."
    exit 0
}

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

# ------------------------------------------------------------------
# Download
# ------------------------------------------------------------------
$ariaPath = Get-Aria2cPath -CustomPath $Aria2Path

if ($ariaPath -and -not $UseCurl) {
    Write-Host "Using aria2c: $ariaPath"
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
    if ($SkipExisting) {
        $ariaArgs += "--conditional-get=true"
    }
    if ($Proxy) {
        $ariaArgs += "--all-proxy=$Proxy"
    }
    & $ariaPath @ariaArgs
    if ($LASTEXITCODE -ne 0) {
        throw "aria2c failed with exit code $LASTEXITCODE"
    }
}
else {
    Write-Host "Using curl.exe with resume enabled."
    foreach ($item in $planArray) {
        $target = Join-Path $OutDir $item.file
        if ($SkipExisting -and (Test-Path -LiteralPath $target)) {
            Write-Host "Skip existing: $($item.file)"
            continue
        }
        if (Test-CompleteFile -Path $target -ExpectedBytes $item.bytes) {
            Write-Host "Already complete: $($item.file)"
            continue
        }
        Write-Host "Downloading: $($item.file)"
        $curlArgs = @(
            "-L", "-C", "-",
            "--retry", "20",
            "--retry-delay", "10",
            "--fail",
            "--output", $target
        )
        if ($Proxy) { $curlArgs += "--proxy"; $curlArgs += $Proxy }
        $curlArgs += $item.url
        & curl.exe @curlArgs
        if ($LASTEXITCODE -ne 0) {
            throw "curl.exe failed for $($item.url) with exit code $LASTEXITCODE"
        }
    }
}

# ------------------------------------------------------------------
# Verify MD5
# ------------------------------------------------------------------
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
            throw "MD5 mismatch: $($item.file) expected=$expected actual=$actual"
        }
    }
    Write-Host "MD5 verification passed."
}

Write-Host "Download complete."
