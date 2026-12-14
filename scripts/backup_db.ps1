param(
    [string]$DbPath = ".\var\stillworks.db",
    [string]$BackupDir = ".\var\backups"
)

if (-not (Test-Path $DbPath)) {
    Write-Host "No SQLite database found at $DbPath"
    exit 0
}
New-Item -ItemType Directory -Force -Path $BackupDir | Out-Null
$ts = Get-Date -Format "yyyyMMdd_HHmmss"
$dest = Join-Path $BackupDir "stillworks_$ts.db"
Copy-Item $DbPath $dest
Write-Host "Backup created: $dest"
