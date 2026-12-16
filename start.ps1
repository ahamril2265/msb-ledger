# MSB Ledger: start everything with one command.
#   powershell -ExecutionPolicy Bypass -File E:\MSB\msb-ledger\start.ps1
# Starts (only what isn't already running):
#   1. the project's PostgreSQL database (port 5434)
#   2. the Firebird server, needed only to re-import from SQL Account (port 3050)
#   3. the MSB Ledger app (port 8040), then opens it in the browser.
# Safe to run again: anything already running is left alone.

param([switch]$NoBrowser)   # -NoBrowser: don't open the browser at the end

$ErrorActionPreference = 'Stop'
$Root     = $PSScriptRoot
$PgBin    = 'C:\Program Files\PostgreSQL\18\bin'
$PgData   = Join-Path $Root 'data\pg'
$Firebird = 'E:\MSB\_work\firebird3\firebird.exe'
$AppPort  = 8040

function Test-Port([int]$Port) {
    try { $c = New-Object Net.Sockets.TcpClient; $c.Connect('127.0.0.1', $Port); $c.Close(); return $true } catch { return $false }
}
function Wait-Port([int]$Port, [int]$Seconds) {
    for ($i = 0; $i -lt $Seconds; $i++) { if (Test-Port $Port) { return $true }; Start-Sleep -Seconds 1 }
    return $false
}

Write-Host "`nMSB Ledger" -ForegroundColor Cyan

# 1. PostgreSQL
if (Test-Port 5434) {
    Write-Host "  [ok] Database already running (port 5434)" -ForegroundColor Green
} else {
    Write-Host "  ...  Starting database"
    # pg_ctl must not hold this window's output, so it is started as its own hidden process
    Start-Process -FilePath (Join-Path $PgBin 'pg_ctl.exe') -ArgumentList @('-D', "`"$PgData`"", '-l', "`"$Root\data\pg.log`"", 'start') -WindowStyle Hidden
    if (Wait-Port 5434 30) { Write-Host "  [ok] Database started" -ForegroundColor Green }
    else { Write-Host "  [!!] Database did not start. See $Root\data\pg.log" -ForegroundColor Red; exit 1 }
}

# 2. Firebird (optional: only for re-importing from SQL Account)
if (Test-Port 3050) {
    Write-Host "  [ok] Firebird already running (port 3050)" -ForegroundColor Green
} elseif (Test-Path $Firebird) {
    Start-Process -FilePath $Firebird -ArgumentList '-a' -WindowStyle Hidden
    if (Wait-Port 3050 15) { Write-Host "  [ok] Firebird started" -ForegroundColor Green }
    else { Write-Host "  [--] Firebird did not start. The app works; only 'Re-import from SQL Account' needs it." -ForegroundColor Yellow }
} else {
    Write-Host "  [--] Firebird not found at $Firebird. Only 'Re-import from SQL Account' needs it." -ForegroundColor Yellow
}

# 3. The app
if (Test-Port $AppPort) {
    Write-Host "  [ok] MSB Ledger already running (port $AppPort)" -ForegroundColor Green
} else {
    if (-not (Test-Path (Join-Path $Root 'frontend\dist\index.html'))) {
        Write-Host "  ...  Building the web screens (first run)"
        Push-Location (Join-Path $Root 'frontend'); npm install; npm run build; Pop-Location
    }
    Write-Host "  ...  Starting MSB Ledger"
    Start-Process -FilePath 'python' -ArgumentList @('-m', 'uvicorn', 'main:app', '--port', "$AppPort", '--app-dir', "`"$Root\backend`"") `
        -WorkingDirectory (Join-Path $Root 'backend') -WindowStyle Minimized
    if (Wait-Port $AppPort 30) { Write-Host "  [ok] MSB Ledger started" -ForegroundColor Green }
    else { Write-Host "  [!!] MSB Ledger did not start. Run it by hand to see the error:" -ForegroundColor Red
           Write-Host "       cd $Root\backend; python -m uvicorn main:app --port $AppPort"; exit 1 }
}

Write-Host "`n  Office      http://localhost:$AppPort/admin"
Write-Host "  Field sales http://localhost:$AppPort/sales"
Write-Host "  POS till    http://localhost:$AppPort/pos`n"
if (-not $NoBrowser) { Start-Process "http://localhost:$AppPort/" }
