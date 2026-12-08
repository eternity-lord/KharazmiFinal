"""Static safety contracts for the Windows firewall helper."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_firewall_rule_is_private_inbound_and_removal_is_owner_checked():
    text = (ROOT / 'scripts/windows/firewall.ps1').read_text(encoding='utf-8')
    assert '-Profile Private' in text
    assert '-Direction Inbound' in text
    assert '-Protocol TCP' in text
    assert '-Group KharazmiServer' in text
    assert "DisplayGroup -ne 'KharazmiServer'" in text
    assert 'Remove-NetFirewallRule' in text
    assert "ValidateRange(1, 65535)" in text


def test_windows_ci_exercises_firewall_rule():
    text = (ROOT / '.github/workflows/windows-bundle.yml').read_text(encoding='utf-8')
    assert 'scripts/windows/smoke_firewall.ps1' in text


def test_firewall_rule_management_does_not_depend_on_cim():
    text = (ROOT / 'scripts/windows/firewall.ps1').read_text(encoding='utf-8')
    assert 'HNetCfg.FwPolicy2' in text
    assert 'HNetCfg.FWRule' in text
    assert 'NetFirewallRule' not in text
