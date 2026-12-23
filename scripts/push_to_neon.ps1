# Copy the local MSB Ledger database (port 5434) into a Neon database, replacing what is there.
#   powershell -ExecutionPolicy Bypass -File scripts\push_to_neon.ps1
# It asks for Neon's DIRECT connection string without showing it (or reads it from $env:NEON_URL). The string holds your Neon
# password, so it is never written to a file or put on a command line, where other programs could read it. The temporary copy
# of the database is deleted at the end, also when something goes wrong.
$ErrorActionPreference = 'Stop'
$PgBin = 'C:\Program Files\PostgreSQL\18\bin'
$Url = $env:NEON_URL
if (-not $Url) { $Url = [Net.NetworkCredential]::new('', (Read-Host -AsSecureString 'Neon DIRECT connection string')).Password }
try { $u = [Uri]$Url } catch { $u = $null }
if (-not $u -or $u.Scheme -notlike 'postgres*' -or $u.Host -notlike '*.neon.tech' -or $u.UserInfo -notlike '*:*') {
    Write-Host "That does not look like a Neon connection string." -ForegroundColor Red; exit 1
}
$who = $u.UserInfo.Split(':', 2)

$dump = Join-Path $env:TEMP ("msb-" + [Guid]::NewGuid().ToString('N') + ".sql")
try {
    Write-Host "1/3 Copying the local database..."
    & "$PgBin\pg_dump.exe" -h localhost -p 5434 -U msb -d msbledger --no-owner --no-privileges --clean --if-exists -f $dump
    if ($LASTEXITCODE) { throw 'pg_dump failed (is the local database running? run start.ps1)' }

    Write-Host "2/3 Loading it into Neon (this replaces the MSB Ledger tables there)..."
    $env:PGHOST = $u.Host; $env:PGPORT = $(if ($u.Port -gt 0) { $u.Port } else { 5432 }); $env:PGDATABASE = $u.AbsolutePath.Trim('/')
    $env:PGUSER = [Uri]::UnescapeDataString($who[0]); $env:PGPASSWORD = [Uri]::UnescapeDataString($who[1])
    $env:PGSSLMODE = 'verify-full'                    # prove we are talking to Neon before sending anything
    $env:PGSSLROOTCERT = python -c "import certifi; print(certifi.where())"
    if (-not $env:PGSSLROOTCERT) { throw 'Install the Python packages first: pip install -r requirements-pc.txt' }
    & "$PgBin\psql.exe" -X -v ON_ERROR_STOP=1 -q -f $dump
    if ($LASTEXITCODE) { throw 'Loading into Neon failed' }

    Write-Host "3/3 Checking the database version and logins..."
    $env:DATABASE_URL = $Url
    python "$PSScriptRoot\..\backend\migrate.py"      # gives the limited login its rights back
    if ($LASTEXITCODE) { throw 'migrate.py failed' }
    Write-Host "Done. The Neon database now matches this PC." -ForegroundColor Green
} catch {
    Write-Host "Stopped: $($_.Exception.Message)" -ForegroundColor Red; exit 1
} finally {
    if (Test-Path $dump) { Remove-Item $dump -Force }
    foreach ($n in 'PGHOST', 'PGPORT', 'PGDATABASE', 'PGUSER', 'PGPASSWORD', 'PGSSLMODE', 'PGSSLROOTCERT', 'DATABASE_URL') { Remove-Item "Env:$n" -ErrorAction SilentlyContinue }
}
