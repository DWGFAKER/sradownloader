$ErrorActionPreference = "Stop"
try {
    & .\download_sra.ps1 -Sample SRS908519 -Database ncbi -MetadataOnly
}
catch {
    Write-Host "Exception: $($_.Exception.GetType().FullName)"
    Write-Host "Message: $($_.Exception.Message)"
    Write-Host "ScriptStackTrace: $($_.ScriptStackTrace)"
}
