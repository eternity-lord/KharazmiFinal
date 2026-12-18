"""Safety contracts for Windows installer and its configuration helper."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_installer_update_decision_and_preservation_are_explicit():
    script = (ROOT / 'scripts/windows/KharazmiServer.iss').read_text(encoding='utf-8-sig')
    assert "FileExists(DataDir + '\\gaj_db.db')" in script
    assert 'PrivilegesRequired=admin' in script
    assert 'KharazmiServer-Setup' in script
    assert 'FirstAdmin' in script
    assert 'usUninstall' in script
    assert 'WizardSilent' in script
    assert 'AdminWizard.ps1' in script


def test_setup_helper_refuses_existing_fresh_configuration_and_checks_health():
    script = (ROOT / 'scripts/windows/setup-helper.ps1').read_text(encoding='utf-8-sig')
    assert "[ValidateSet('Prepare','Finalize','Uninstall')]" in script
    assert 'RNGCryptoServiceProvider' in script
    assert 'ENV=production' in script
    assert 'JWT_SECRET_KEY=' in script
    assert 'Test-Path -LiteralPath $config' in script
    assert '/_installer/health' in script
    assert 'Stop-Service' in script and 'Start-Service' in script
    assert 'gaj_db.db' in script


def test_ci_uses_preinstalled_verified_inno_without_downgrade():
    workflow = (ROOT / '.github/workflows/windows-bundle.yml').read_text(encoding='utf-8')
    assert 'Verify preinstalled Inno Setup 6.7.1 build tool' in workflow
    assert "FileVersion" in workflow and "6.7.1" in workflow
    assert 'choco install innosetup' not in workflow


def test_fresh_install_clears_preexisting_explicit_data_directory_acls():
    script = (ROOT / 'scripts/windows/setup-helper.ps1').read_text(encoding='utf-8-sig')
    reset = script.index('& icacls.exe $data /reset')
    restriction = script.index('& icacls.exe $data /inheritance:r')
    create_config = script.index('[IO.File]::Open($config, [IO.FileMode]::CreateNew')
    assert reset < restriction < create_config
    smoke = (ROOT / 'scripts/windows/smoke_installer.py').read_text(encoding='utf-8')
    assert '*S-1-1-0:(OI)(CI)F' in smoke
    assert 'Unexpected data directory permissions' in smoke


def test_register_service_logs_safe_numeric_native_failure_not_raw_output():
    script = (ROOT / 'scripts/windows/setup-helper.ps1').read_text(encoding='utf-8-sig')
    assert "'Service registration Windows error: {0}' -f $serviceErrorCode" in script
    assert 'WriteAllText($config' not in script
    assert 'Service registration output: $serviceOutput' not in script


def test_service_registration_handles_paths_with_spaces_without_native_shell_quoting():
    script = (ROOT / 'scripts/windows/setup-helper.ps1').read_text(encoding='utf-8-sig')
    smoke = (ROOT / 'scripts/windows/smoke_installer.py').read_text(encoding='utf-8')
    assert 'CreateServiceW' in script and 'OpenSCManagerW' in script
    assert '[Kharazmi.NativeService]::Create' in script
    assert "root / 'program files fixture'" in smoke
    assert "root / 'data dir fixture'" in smoke


def test_interrupted_fresh_install_can_resume_only_with_explicit_user_confirmation():
    installer = (ROOT / 'scripts/windows/KharazmiServer.iss').read_text(encoding='utf-8-sig')
    helper = (ROOT / 'scripts/windows/setup-helper.ps1').read_text(encoding='utf-8-sig')
    assert 'ResumeConfig := False' in installer
    assert 'if WizardSilent then' in installer
    assert 'MB_YESNO or MB_DEFBUTTON2' in installer
    assert "Params := Params + ' -ResumeConfig'" in installer
    assert '[switch]$ResumeConfig' in helper
    assert "Test-Path -LiteralPath $db" in helper
    assert 'Check-PrivateAcl $config' in helper
    assert 'Check-PrivateAcl $data' in helper


def test_synthetic_recovery_acl_is_prepared_like_real_fresh_data():
    smoke = (ROOT / 'scripts/windows/smoke_installer.py').read_text(encoding='utf-8')
    section = smoke.split("recovery = root / 'recovery fixture'", 1)[1].split("recovery_config =", 1)[0]
    assert "str(recovery), '/reset'" in section
    assert section.index("str(recovery), '/reset'") < section.index("'/inheritance:r'")


def test_recovery_acl_check_does_not_depend_on_powershell_module_lookup():
    script = (ROOT / 'scripts/windows/setup-helper.ps1').read_text(encoding='utf-8-sig')
    section = script.split('function Check-PrivateAcl', 1)[1].split('function Validate-ResumeConfig', 1)[0]
    assert '$item.GetAccessControl()' in section
    assert 'Get-Acl' not in section


def test_recovery_windows_database_path_comparison_is_case_insensitive():
    script = (ROOT / 'scripts/windows/setup-helper.ps1').read_text(encoding='utf-8-sig')
    section = script.split('function Validate-ResumeConfig', 1)[1].split('function Read-Port', 1)[0]
    assert "$_ -ieq $expected" in section
    assert "$_ -ceq 'ENV=production'" in section


def test_recovery_fixture_uses_resolved_windows_temp_directory():
    smoke = (ROOT / 'scripts/windows/smoke_installer.py').read_text(encoding='utf-8')
    assert "(recovery.resolve() / 'gaj_db.db').as_posix()" in smoke


def test_health_ownership_check_does_not_depend_on_cim_and_fails_closed():
    script = (ROOT / 'scripts/windows/setup-helper.ps1').read_text(encoding='utf-8-sig')
    section = script.split('function Wait-Health', 1)[1].split('\ntry {', 1)[0]
    assert 'Get-NetTCPConnection' not in section
    assert '[Kharazmi.TcpOwners]::ListeningOwners' in section
    assert '[IO.Path]::GetFullPath($owner.Path) -ieq [IO.Path]::GetFullPath($server)' in section
    assert 'GetExtendedTcpTable' in script
    assert "throw 'Server startup or health check failed.'" in section


def test_update_repairs_private_firewall_after_interrupted_fresh_install():
    script = (ROOT / 'scripts/windows/setup-helper.ps1').read_text(encoding='utf-8-sig')
    section = script.split("$phase = 'health-check'", 1)[1].split('    } else {', 1)[0]
    assert "$phase = 'private-firewall'" in section
    assert "-Action Ensure -Port $chosenPort -ProgramPath $server" in section
    assert "if ($Update -eq 'false')" not in section


def test_installer_and_wizard_use_the_same_packaged_native_listener_lookup():
    script_dir = ROOT / 'scripts/windows'
    installer = (script_dir / 'KharazmiServer.iss').read_text(encoding='utf-8-sig')
    wizard = (script_dir / 'AdminWizard.ps1').read_text(encoding='utf-8-sig')
    owners = (script_dir / 'tcp-owners.ps1').read_text(encoding='utf-8-sig')
    assert 'Source: "tcp-owners.ps1"; DestDir: "{app}"' in installer
    assert "Join-Path $PSScriptRoot 'tcp-owners.ps1'" in wizard
    assert '[Kharazmi.TcpOwners]::ListeningOwners($port)' in wizard
    assert 'Get-NetTCPConnection' not in wizard
    assert 'GetExtendedTcpTable' in owners
