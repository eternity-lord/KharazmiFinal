"""Static safety contracts for the Windows firewall helper."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_firewall_rule_is_private_inbound_and_removal_is_owner_checked():
    text = (ROOT / 'scripts/windows/firewall.ps1').read_text(encoding='utf-8')
    assert '$rule.Profiles = 2' in text  # Private only
    assert '$rule.Direction = 1' in text  # Inbound
    assert '$rule.Protocol = 6' in text  # TCP
    assert '$rule.Action = 1' in text  # Allow
    assert '$rule.LocalPorts = [string]$Port' in text
    assert '$rule.ApplicationName = [IO.Path]::GetFullPath($ProgramPath)' in text
    assert '$rule.EdgeTraversal = $false' in text
    assert "$group = 'KharazmiServer'" in text
    guard = '$existing.Count -gt 1 -or ($existing.Count -eq 1 -and $existing[0].Grouping -cne $group)'
    assert text.index(guard) < text.index('$rules.Remove($displayName)')
    assert "ValidateRange(1, 65535)" in text


def test_windows_ci_exercises_firewall_rule():
    text = (ROOT / '.github/workflows/windows-bundle.yml').read_text(encoding='utf-8')
    assert 'scripts/windows/smoke_firewall.ps1' in text


def test_firewall_rule_management_does_not_depend_on_cim():
    text = (ROOT / 'scripts/windows/firewall.ps1').read_text(encoding='utf-8')
    assert 'HNetCfg.FwPolicy2' in text
    assert 'HNetCfg.FWRule' in text
    assert 'NetFirewallRule' not in text
