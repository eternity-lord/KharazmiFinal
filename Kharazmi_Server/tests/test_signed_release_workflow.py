"""Static safeguards for the separate Android release workflow."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_release_workflow_is_manual_or_tag_only_and_cleans_keystore():
    workflow = (ROOT / '.github/workflows/android-release.yml').read_text(encoding='utf-8')
    assert 'workflow_dispatch:' in workflow
    assert "- 'v*'" in workflow
    assert 'pull_request:' not in workflow
    assert 'set -x' not in workflow
    assert 'ANDROID_KEYSTORE_BASE64: ${{ secrets.ANDROID_KEYSTORE_BASE64 }}' in workflow
    for name in ('ANDROID_KEYSTORE_PASSWORD', 'ANDROID_KEY_ALIAS', 'ANDROID_KEY_PASSWORD'):
        assert f'{name}: ${{{{ secrets.{name} }}}}' in workflow
    assert 'base64 --decode' in workflow and 'RUNNER_TEMP' in workflow
    assert ':app:assembleRelease' in workflow
    assert 'apksigner' in workflow and '--print-certs' in workflow
    assert 'certificate SHA-256 digest:' in workflow
    assert 'name: kharazmi-release-apk' in workflow
    assert 'if: always()' in workflow and 'rm -f --' in workflow
    assert 'if-no-files-found: error' in workflow


def test_release_signing_config_is_environment_based_and_minification_stays_off():
    build = (ROOT / 'KharazmiAdmin/app/build.gradle.kts').read_text(encoding='utf-8')
    for name in ('ANDROID_KEYSTORE_PATH', 'ANDROID_KEYSTORE_PASSWORD', 'ANDROID_KEY_ALIAS', 'ANDROID_KEY_PASSWORD'):
        assert f'environmentVariable("{name}")' in build
    assert 'signingConfigs' in build and 'signingConfig' in build
    assert 'isMinifyEnabled = false' in build


def test_secret_validation_and_cleanup_run_without_exposing_inputs(tmp_path):
    import base64
    import os
    import shutil
    import subprocess
    import textwrap

    import pytest

    if not shutil.which('bash') or not shutil.which('base64'):
        pytest.skip('requires bash and base64')
    workflow = (ROOT / '.github/workflows/android-release.yml').read_text(encoding='utf-8')
    section = workflow.split('      - name: Check signing secrets and create temporary keystore', 1)[1].split('      - name: Checkout', 1)[0]
    script = textwrap.dedent(section.split('        run: |\n', 1)[1])
    cleanup = 'rm -f -- "$RUNNER_TEMP/kharazmi-release-keystore.jks" "$RUNNER_TEMP/kharazmi-release-verification.txt"'
    env = dict(os.environ, RUNNER_TEMP=str(tmp_path), GITHUB_ENV=str(tmp_path / 'github-env'),
               ANDROID_KEYSTORE_BASE64=base64.b64encode(b'fake fixture keystore').decode(),
               ANDROID_KEYSTORE_PASSWORD='synthetic-store-secret', ANDROID_KEY_ALIAS='synthetic-alias',
               ANDROID_KEY_PASSWORD='synthetic-key-secret')
    for missing in ('ANDROID_KEYSTORE_BASE64', 'ANDROID_KEYSTORE_PASSWORD', 'ANDROID_KEY_ALIAS', 'ANDROID_KEY_PASSWORD'):
        result = subprocess.run(['bash', '-c', script], env=dict(env, **{missing: ''}), capture_output=True, text=True)
        assert result.returncode != 0 and f'Missing required signing secret: {missing}' in result.stdout
        assert 'synthetic-store-secret' not in result.stdout + result.stderr
        assert not (tmp_path / 'kharazmi-release-keystore.jks').exists()
    result = subprocess.run(['bash', '-c', script], env=env, capture_output=True, text=True)
    assert result.returncode == 0
    assert not any(env[name] in result.stdout + result.stderr for name in ('ANDROID_KEYSTORE_BASE64', 'ANDROID_KEYSTORE_PASSWORD', 'ANDROID_KEY_ALIAS', 'ANDROID_KEY_PASSWORD'))
    keystore = tmp_path / 'kharazmi-release-keystore.jks'
    assert keystore.read_bytes() == b'fake fixture keystore'
    assert keystore.stat().st_mode & 0o077 == 0
    subprocess.run(['bash', '-c', cleanup], env=env, check=True)
    assert not keystore.exists()


def test_verify_step_only_prints_digest_and_rejects_bad_signature(tmp_path):
    import os
    import shutil
    import subprocess
    import textwrap

    import pytest

    if not shutil.which('bash') or not shutil.which('awk'):
        pytest.skip('requires bash and awk')
    workflow = (ROOT / '.github/workflows/android-release.yml').read_text(encoding='utf-8')
    section = workflow.split('      - name: Verify signature and show certificate SHA-256 only', 1)[1].split('      - name: Remove temporary signing files', 1)[0]
    script = textwrap.dedent(section.split('        run: |\n', 1)[1])
    signer = tmp_path / 'sdk' / 'build-tools' / '34.0.0' / 'apksigner'
    signer.parent.mkdir(parents=True)
    signer.write_text("#!/bin/sh\necho 'Signer #1 certificate DN: private synthetic metadata'\necho 'Signer #1 certificate SHA-256 digest: " + 'a' * 64 + "'\n")
    signer.chmod(0o700)
    apk = tmp_path / 'KharazmiAdmin/app/build/outputs/apk/release/app-release.apk'
    apk.parent.mkdir(parents=True)
    apk.write_bytes(b'synthetic')
    env = dict(os.environ, ANDROID_HOME=str(tmp_path / 'sdk'), RUNNER_TEMP=str(tmp_path))
    result = subprocess.run(['bash', '-c', script], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert result.returncode == 0
    assert result.stdout.strip() == 'Certificate SHA-256: ' + 'a' * 64
    assert 'private synthetic metadata' not in result.stdout + result.stderr
    signer.write_text('#!/bin/sh\nexit 1\n')
    result = subprocess.run(['bash', '-c', script], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert result.returncode != 0 and 'signature verification failed' in result.stdout.lower()


def test_verify_accepts_colon_separated_sha256_without_disclosing_other_metadata(tmp_path):
    import os
    import shutil
    import subprocess
    import textwrap

    import pytest

    if not shutil.which('bash') or not shutil.which('awk'):
        pytest.skip('requires bash and awk')
    workflow = (ROOT / '.github/workflows/android-release.yml').read_text(encoding='utf-8')
    section = workflow.split('      - name: Verify signature and show certificate SHA-256 only', 1)[1].split('      - name: Remove temporary signing files', 1)[0]
    script = textwrap.dedent(section.split('        run: |\n', 1)[1])
    signer = tmp_path / 'sdk' / 'build-tools' / '34.0.0' / 'apksigner'
    signer.parent.mkdir(parents=True)
    separated = ':'.join(['AB'] * 32)
    signer.write_text("#!/bin/sh\nprintf '%s\\r\\n' 'Signer #1 certificate DN: synthetic private' 'Signer #1 certificate SHA-256 digest: " + separated + "'\n")
    signer.chmod(0o700)
    apk = tmp_path / 'KharazmiAdmin/app/build/outputs/apk/release/app-release.apk'
    apk.parent.mkdir(parents=True)
    apk.write_bytes(b'synthetic')
    env = dict(os.environ, ANDROID_HOME=str(tmp_path / 'sdk'), RUNNER_TEMP=str(tmp_path))
    result = subprocess.run(['bash', '-c', script], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert result.returncode == 0
    assert result.stdout.strip() == 'Certificate SHA-256: ' + 'ab' * 32
    assert 'synthetic private' not in result.stdout + result.stderr


def test_verify_accepts_new_apksigner_v3_format_and_rejects_multiple_signers(tmp_path):
    import os
    import shutil
    import subprocess
    import textwrap

    import pytest

    if not shutil.which('bash') or not shutil.which('awk'):
        pytest.skip('requires bash and awk')
    workflow = (ROOT / '.github/workflows/android-release.yml').read_text(encoding='utf-8')
    section = workflow.split('      - name: Verify signature and show certificate SHA-256 only', 1)[1].split('      - name: Remove temporary signing files', 1)[0]
    script = textwrap.dedent(section.split('        run: |\n', 1)[1])
    signer = tmp_path / 'sdk' / 'build-tools' / '37.0.0' / 'apksigner'
    signer.parent.mkdir(parents=True)
    apk = tmp_path / 'KharazmiAdmin/app/build/outputs/apk/release/app-release.apk'
    apk.parent.mkdir(parents=True)
    apk.write_bytes(b'synthetic')
    env = dict(os.environ, ANDROID_HOME=str(tmp_path / 'sdk'), RUNNER_TEMP=str(tmp_path))
    digest_line = 'V3.0 Signer: (minSdkVersion=28, maxSdkVersion=2147483647) certificate SHA-256 digest: ' + 'a' * 64
    signer.write_text("#!/bin/sh\nprintf '%s\\n' 'V3.0 Signer: certificate DN: private metadata' '" + digest_line + "'\n")
    signer.chmod(0o700)
    result = subprocess.run(['bash', '-c', script], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert result.returncode == 0
    assert result.stdout.strip() == 'Certificate SHA-256: ' + 'a' * 64
    assert 'private metadata' not in result.stdout + result.stderr
    with signer.open('a') as f:
        f.write("printf '%s\\n' 'V3.1 Signer: certificate SHA-256 digest: " + 'b' * 64 + "'\n")
    result = subprocess.run(['bash', '-c', script], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert result.returncode != 0
    assert 'a' * 64 not in result.stdout + result.stderr
    assert 'b' * 64 not in result.stdout + result.stderr


def test_upgrade_compares_package_version_and_certificate_before_upload():
    workflow = (ROOT / '.github/workflows/android-release.yml').read_text(encoding='utf-8')
    assert 'run-id: ${{ inputs.previous_android_run }}' in workflow
    assert workflow.index('scripts/verify_android_upgrade.py') < workflow.index('name: Upload verified APK')
    assert (ROOT / 'scripts/verify_android_upgrade.py').is_file()


def test_upgrade_identity_blocks_different_apk_key(monkeypatch):
    import runpy
    import subprocess

    import pytest

    script = runpy.run_path(str(ROOT / 'scripts/verify_android_upgrade.py'))
    monkeypatch.setattr('sys.argv', ['verify_android_upgrade.py', 'tools', 'old.apk', 'new.apk'])

    def fixture_output(command, **_kwargs):
        if command[0].name == 'apksigner':
            digest = ('a' if command[-1].name == 'old.apk' else 'b') * 64
            return f'V3.0 Signer: (minSdkVersion=28, maxSdkVersion=2147483647) certificate SHA-256 digest: {digest}\n'
        version = 2 if command[-1].name == 'old.apk' else 3
        return f"package: name='com.example.kharazmiadmin' versionCode='{version}' versionName='1.0.0'"

    monkeypatch.setattr(subprocess, 'check_output', fixture_output)
    with pytest.raises(SystemExit, match='Upgrade rejected'):
        script['main']()
