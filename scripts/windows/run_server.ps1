# Synthetic local testing only. Never point this launcher at the real database.
$ErrorActionPreference = 'Stop'
$root = [System.IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..'))
$db = Join-Path $root 'test-data\kharazmi-test.sqlite3'
$venvPython = Join-Path $root '.venv\Scripts\python.exe'
$python = if (Test-Path -LiteralPath $venvPython) { $venvPython } else { 'python' }
$env:PYTHONUTF8 = '1'
$env:ENV = 'test'
$env:KHARAZMI_UPLOAD_ROOT = Join-Path $root 'test-data\uploads'

if (-not (Test-Path -LiteralPath $db)) {
    Write-Host 'Creating synthetic test database...'
    & $python (Join-Path $root 'Kharazmi_Server\scripts\seed_test_data.py') --db $db
    if ($LASTEXITCODE -ne 0) { exit 1 }
}
$env:ROOT = $root
$env:DB_PATH = $db
& $python -c "import os,pathlib,sqlite3; p=pathlib.Path(os.environ['DB_PATH']).resolve(); assert p.name.lower()!='gaj_db.db'; assert p==pathlib.Path(os.environ['ROOT']).resolve() / 'test-data' / 'kharazmi-test.sqlite3'; c=sqlite3.connect(p.as_uri()+'?mode=ro',uri=True); assert c.execute('SELECT version FROM synthetic_seed_marker').fetchone()==(1,); c.close()"
if ($LASTEXITCODE -ne 0) { Write-Error 'Refusing unrecognized or unsafe database.'; exit 1 }
$env:DATABASE_URL = 'sqlite:///' + $db.Replace('\', '/')
if (-not $env:JWT_SECRET_KEY) {
    $env:JWT_SECRET_KEY = & $python -c 'import secrets; print(secrets.token_hex(32))'
    if ($LASTEXITCODE -ne 0 -or -not $env:JWT_SECRET_KEY) { exit 1 }
}
Write-Host 'Test server listens on all network interfaces, HTTP port 8000. FAKE DATA ONLY.'
Write-Host 'Use the Wi-Fi IPv4 address below in the app: http://IP:8000'
ipconfig
Set-Location (Join-Path $root 'Kharazmi_Server')
& $python -m uvicorn main:app --host 0.0.0.0 --port 8000
exit $LASTEXITCODE
