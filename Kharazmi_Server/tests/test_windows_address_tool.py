"""Address tool must only display IPv4 addresses and the configured port."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_address_tool_does_not_print_env_and_excludes_loopback():
    script = (ROOT / 'scripts/windows/ShowAddress.ps1').read_text(encoding='utf-8-sig')
    assert "'^PORT=([0-9]{1,5})$'" in script
    assert "'127.*'" in script
    assert "'169.254.*'" in script
    assert 'http://' in script
    assert 'Get-NetIPAddress' in script
    assert 'JWT_SECRET_KEY' not in script
