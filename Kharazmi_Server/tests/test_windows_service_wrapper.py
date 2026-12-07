"""Static contracts for the bundled native Windows service wrapper."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_wrapper_stops_server_through_private_stdin_before_fallback_kill():
    source = (ROOT / 'scripts/windows/KharazmiService.cs').read_text(encoding='utf-8')
    assert 'RedirectStandardInput = true' in source
    assert 'StandardInput.WriteLine("STOP")' in source
    assert source.index('StandardInput.WriteLine("STOP")') < source.index('process.Kill()')
    assert '--service-stdio' in source
    assert 'UseShellExecute = false' in source
    assert 'JWT_SECRET_KEY' not in source


def test_windows_ci_builds_wrapper_and_exercises_service():
    workflow = (ROOT / '.github/workflows/windows-bundle.yml').read_text(encoding='utf-8')
    assert 'scripts/windows/KharazmiService.cs' in workflow
    assert 'scripts/windows/smoke_service.py' in workflow


def test_windows_compiler_uses_resolved_native_source_and_output_paths():
    workflow = (ROOT / '.github/workflows/windows-bundle.yml').read_text(encoding='utf-8')
    assert "Resolve-Path 'scripts\\windows\\KharazmiService.cs'" in workflow
    assert "Join-Path (Resolve-Path 'dist').Path 'KharazmiService.exe'" in workflow
    assert '& $csc /nologo /target:exe "/out:$serviceExe" /reference:System.ServiceProcess.dll $sourceFile' in workflow
