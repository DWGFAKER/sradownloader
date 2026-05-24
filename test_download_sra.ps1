#Requires -Version 5.1
$ErrorActionPreference = "Stop"

$tests = @(
    @{ Name = "ENA-Project";   Args = @("-Project", "PRJEB110936", "-MetadataOnly") }
    @{ Name = "ENA-Study";     Args = @("-Study", "ERP012128", "-MetadataOnly") }
    @{ Name = "ENA-Sample";    Args = @("-Sample", "SAMEA122059347", "-MetadataOnly") }
    @{ Name = "ENA-RunList";   Args = @("-RunList", "ERR16933177,ERR16933178", "-MetadataOnly") }
    @{ Name = "NCBI-Project";  Args = @("-Project", "PRJNA257197", "-Database", "ncbi", "-MetadataOnly") }
    @{ Name = "NCBI-Study";    Args = @("-Study", "SRP045416", "-Database", "ncbi", "-MetadataOnly") }
    @{ Name = "NCBI-Sample";   Args = @("-Sample", "SRS908519", "-Database", "ncbi", "-MetadataOnly") }
    @{ Name = "NCBI-RunList";  Args = @("-RunList", "SRR1972917,SRR1972918", "-Database", "ncbi", "-MetadataOnly") }
)

$results = New-Object System.Collections.Generic.List[object]
$scriptPath = Join-Path $PSScriptRoot "download_sra.ps1"

foreach ($test in $tests) {
    Write-Host "`n[Test] $($test.Name) ..." -ForegroundColor Cyan
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $proc = $null
    try {
        $psi = New-Object System.Diagnostics.ProcessStartInfo
        $psi.FileName = "powershell.exe"
        $psi.Arguments = "-ExecutionPolicy Bypass -File `"$scriptPath`" $($test.Args -join ' ')"
        $psi.RedirectStandardOutput = $true
        $psi.RedirectStandardError = $true
        $psi.UseShellExecute = $false
        $psi.CreateNoWindow = $true
        $proc = [System.Diagnostics.Process]::Start($psi)
        $stdout = $proc.StandardOutput.ReadToEnd()
        $stderr = $proc.StandardError.ReadToEnd()
        $proc.WaitForExit(120000) | Out-Null
        if (-not $proc.HasExited) {
            $proc.Kill()
            throw "Timeout after 120s"
        }
        if ($proc.ExitCode -eq 0) {
            Write-Host "  PASS  ($($sw.Elapsed.TotalSeconds.ToString('0.0'))s)" -ForegroundColor Green
            $results.Add([pscustomobject]@{ Test = $test.Name; Result = "PASS"; Time = $sw.Elapsed.TotalSeconds; Detail = ($stdout -split "`r?`n" | Select-Object -First 5) -join "; " })
        }
        else {
            Write-Host "  FAIL  ($($sw.Elapsed.TotalSeconds.ToString('0.0'))s) ExitCode=$($proc.ExitCode)" -ForegroundColor Red
            $results.Add([pscustomobject]@{ Test = $test.Name; Result = "FAIL"; Time = $sw.Elapsed.TotalSeconds; Detail = ($stderr -split "`r?`n" | Select-Object -First 3) -join "; " })
        }
    }
    catch {
        Write-Host "  FAIL  ($($sw.Elapsed.TotalSeconds.ToString('0.0'))s) $_" -ForegroundColor Red
        $results.Add([pscustomobject]@{ Test = $test.Name; Result = "FAIL"; Time = $sw.Elapsed.TotalSeconds; Detail = $_.Exception.Message })
    }
    finally {
        if ($proc -and -not $proc.HasExited) { $proc.Kill() }
    }
}

Write-Host "`n========================================" -ForegroundColor Yellow
Write-Host "           Test Summary                 " -ForegroundColor Yellow
Write-Host "========================================" -ForegroundColor Yellow
$results | Format-Table -AutoSize
