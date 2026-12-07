"""Static contracts: release is a manual main-only build of a real installer."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_release_is_main_only_and_uploads_real_installer_after_smoke_tests():
    workflow = (ROOT / '.github/workflows/windows-release.yml').read_text(encoding='utf-8')
    assert 'workflow_dispatch:' in workflow
    assert "github.ref == 'refs/heads/main'" in workflow
    assert "github.repository == 'eternity-lord/KharazmiFinal'" in workflow
    assert 'ENV: production' in workflow
    assert 'python-version: \'3.10\'' in workflow
    assert 'smoke_bundle.py' in workflow and 'smoke_installer.py' in workflow
    assert 'needs: production-tests' in workflow
    assert 'name: KharazmiServer-Setup.exe' in workflow
    assert 'path: dist/installer/KharazmiServer-Setup.exe' in workflow
    assert 'if-no-files-found: error' in workflow
    assert '& $iscc $source' in workflow
