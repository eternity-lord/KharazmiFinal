@echo off
setlocal
set "ROOT=%~dp0..\.."
for %%I in ("%ROOT%") do set "ROOT=%%~fI"
set "DB_PATH=%ROOT%\test-data\kharazmi-test.sqlite3"
set "PYTHONUTF8=1"
set "ENV=test"
set "KHARAZMI_UPLOAD_ROOT=%ROOT%\test-data\uploads"
if exist "%ROOT%\.venv\Scripts\python.exe" (
    set "PYTHON=%ROOT%\.venv\Scripts\python.exe"
) else (
    set "PYTHON=python"
)
"%PYTHON%" -c "import sys; from importlib.metadata import version, PackageNotFoundError; from packaging.version import Version; v=version('opentelemetry-api'); f=version('fastapi'); print('FastAPI:',f,'OpenTelemetry API:',v); print('WARNING: FastAPI/OpenTelemetry compatibility is unverified. In your own venv: pip install opentelemetry-api==1.45.3') if Version(v)>Version('1.45.3') or Version(f)>Version('0.165.1') else None" 2>nul
if errorlevel 1 echo WARNING: Could not check versions. Verify dependencies in your own environment.
if not exist "%DB_PATH%" (
    echo Creating synthetic test database...
    "%PYTHON%" "%ROOT%\Kharazmi_Server\scripts\seed_test_data.py" --db "%DB_PATH%"
    if errorlevel 1 exit /b 1
)
rem Resolve paths and check the marker before starting: never use the tracked fixture.
"%PYTHON%" -c "import os, pathlib, sqlite3, sys; p=pathlib.Path(os.environ['DB_PATH']).resolve(); assert p.name.lower()!='gaj_db.db'; assert p==pathlib.Path(os.environ['ROOT']).resolve() / 'test-data' / 'kharazmi-test.sqlite3'; c=sqlite3.connect(p.as_uri()+'?mode=ro',uri=True); assert c.execute('SELECT version FROM synthetic_seed_marker').fetchone()==(1,); c.close()"
if errorlevel 1 (
    echo ERROR: Refusing unrecognized or unsafe database.
    exit /b 1
)
for /f "delims=" %%I in ('"%PYTHON%" -c "import os,pathlib; print('sqlite:///'+pathlib.Path(os.environ['DB_PATH']).resolve().as_posix())"') do set "DATABASE_URL=%%I"
if not defined DATABASE_URL exit /b 1
if not defined JWT_SECRET_KEY for /f "delims=" %%I in ('"%PYTHON%" -c "import secrets; print(secrets.token_hex(32))"') do set "JWT_SECRET_KEY=%%I"
if not defined JWT_SECRET_KEY exit /b 1
echo.
echo Test server listens on all network interfaces, HTTP port 8000.
echo FAKE DATA ONLY. Other devices on your network may reach this server.
echo Find the Wi-Fi IPv4 address below and enter http://IP:8000 in the app.
ipconfig
cd /d "%ROOT%\Kharazmi_Server"
"%PYTHON%" -m uvicorn main:app --host 0.0.0.0 --port 8000
exit /b %errorlevel%
