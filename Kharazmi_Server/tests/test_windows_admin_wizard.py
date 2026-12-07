"""Security contracts for the offline administrator wizard."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_admin_wizard_hides_credentials_and_uses_a_private_stdin_pipe():
    script = (ROOT / 'scripts/windows/AdminWizard.ps1').read_text(encoding='utf-8-sig')
    assert script.count('UseSystemPasswordChar = $true') >= 2
    assert 'RedirectStandardInput = $true' in script
    assert 'UseShellExecute = $false' in script
    assert 'StandardInput.WriteLine($password)' in script
    assert 'StandardInput.WriteLine($confirmation)' in script
    assert 'Stop-Service' in script
    assert 'Start-Service' in script
    assert 'reset-password' in script and 'first-admin' in script
    assert 'Arguments = $password' not in script
    assert 'Write-Host $password' not in script
    assert 'Out-File' not in script


def test_windows_arguments_and_newline_check_use_powershell_quoting():
    script = (ROOT / 'scripts/windows/AdminWizard.ps1').read_text(encoding='utf-8-sig')
    assert '$info.Arguments = \'--data-dir "\' + $dataDir + \'" \' + $cmd' in script
    assert "-match '[\\r\\n]'" in script
    assert 'StandardInputEncoding =' not in script
