"""Guard the batch launcher against nested cmd.exe quoting regressions."""
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_launcher_avoids_nested_python_for_f_command_substitution():
    batch = (ROOT / "scripts/windows/run_server.bat").read_text(encoding="utf8")
    assert 'for /f "delims=" %%I in (\'"%PYTHON%" -c' not in batch
    assert 'powershell.exe -NoProfile -ExecutionPolicy Bypass -File' in batch


def test_powershell_launcher_keeps_synthetic_database_guards():
    script = (ROOT / "scripts/windows/run_server.ps1").read_text(encoding="utf8")
    assert "kharazmi-test.sqlite3" in script
    assert "synthetic_seed_marker" in script
    assert "gaj_db.db" in script
    assert "uvicorn" in script
