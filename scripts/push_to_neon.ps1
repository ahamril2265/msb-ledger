# Copy the local MSB Ledger database (port 5434) into a Neon database, replacing what is there.
#   $env:NEON_URL = "postgresql://...neon.tech/neondb?sslmode=require"   # from Neon: Connection string (direct, not pooled)
#   powershell -ExecutionPolicy Bypass -File scripts\push_to_neon.ps1
# The URL holds your Neon password: it is read from the environment and never written to a file.
param([string]$Url = $env:NEON_URL)
$ErrorActionPreference = 'Stop'
$PgBin = 'C:\Program Files\PostgreSQL\18\bin'
if (-not $Url) { Write-Host "Set NEON_URL to the Neon connection string first (see the comment at the top)." -ForegroundColor Red; exit 1 }
if ($Url -notmatch 'neon\.tech') { Write-Host "NEON_URL does not look like a Neon connection string." -ForegroundColor Red; exit 1 }

$dump = Join-Path $env:TEMP 'msbledger.sql'
Write-Host "1/2 Dumping the local database..."
& "$PgBin\pg_dump.exe" -h localhost -p 5434 -U msb -d msbledger --no-owner --no-privileges --clean --if-exists -f $dump
if ($LASTEXITCODE) { throw 'pg_dump failed (is the local database running? run start.ps1)' }
Write-Host "2/2 Loading it into Neon (this replaces the MSB Ledger tables there)..."
& "$PgBin\psql.exe" $Url -v ON_ERROR_STOP=1 -q -f $dump
if ($LASTEXITCODE) { throw 'Loading into Neon failed' }
Remove-Item $dump
Write-Host "Done. The Neon database now matches this PC." -ForegroundColor Green
