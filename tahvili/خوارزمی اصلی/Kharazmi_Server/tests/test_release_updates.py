import hashlib
import io
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from server_version import CHANNEL, VERSION

from services import release_updates as updates


class Response:
    def __init__(self, data=b'', status=200, location=None):
        self.data = data
        self.status_code = status
        self.is_redirect = location is not None
        self.headers = {'Location': location}

    def iter_content(self, _):
        yield self.data

    def raise_for_status(self):
        assert self.status_code == 200

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass


class GitHub:
    def __init__(self, releases, files=None):
        self.releases = releases
        self.files = files or {}
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append(url)
        assert kwargs['allow_redirects'] is False
        if url == updates.RELEASES:
            return Response(json.dumps(self.releases).encode())
        return self.files[url]

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass


def asset(version, name, data):
    return {'name': name, 'state': 'uploaded', 'size': len(data),
            'digest': f'sha256:{hashlib.sha256(data).hexdigest()}',
            'browser_download_url': f'{updates.ASSET_ROOT}v{version}/{name}'}


def release(version, *assets, draft=False, prerelease=False):
    return {'tag_name': f'v{version}', 'assets': assets, 'draft': draft, 'prerelease': prerelease}


def test_android_uses_latest_stable_version_and_never_mixes_editions():
    version = '1.0.100'
    content = b'{"schema":1,"version":"1.0.100","android":{"original":101,"redesign":500}}'
    manifest = asset(version, 'kharazmi-update.json', content)
    apk = asset(version, f'Kharazmi-{version}.apk', b'APK')
    redesign_old = '1.0.99'
    redesign_content = b'{"schema":1,"version":"1.0.99","android":{"redesign":99}}'
    redesign_manifest = asset(redesign_old, 'kharazmi-update.json', redesign_content)
    redesign_apk = asset(redesign_old, f'Kharazmi-Redesign-{redesign_old}.apk', b'REDESIGN')
    http = GitHub([release(redesign_old, redesign_manifest, redesign_apk), release('1.0.105', draft=True),
                   release(version, manifest, apk), release('1.0.104', prerelease=True)],
                  {manifest['browser_download_url']: Response(content),
                   redesign_manifest['browser_download_url']: Response(redesign_content)})
    result = updates.android_releases(http)
    assert result['original'].versionCode == 101 and result['original'].version == version
    assert result['redesign'].versionCode == 99 and result['redesign'].url == redesign_apk['browser_download_url']


def test_updater_uses_only_valid_same_edition_newer_windows_asset():
    name = 'KharazmiServer-Update.exe'
    ups = [release('1.0.10', asset('1.0.10', name, b'abc')),
           release('1.0.11', asset('1.0.11', name, b'def')),
           release('1.0.12', asset('1.0.12', name, b'def'), prerelease=True),
           release('1.0.13', dict(asset('1.0.13', name, b'def'), browser_download_url='https://example.com/update.exe'))]
    assert updates.windows_release(GitHub(ups), '1.0.9', 'original').version == '1.0.11'
    assert updates.windows_release(GitHub(ups), '1.0.11', 'original') is None
    assert updates.windows_release(GitHub(ups), '1.0.9', 'redesign') is None


@pytest.mark.parametrize('bad_host', ['http://github.com/file', 'https://github.com.evil.example/file'])
def test_download_rejects_untrusted_redirect_before_request(bad_host):
    url = f'{updates.ASSET_ROOT}v1.0.12/updater.exe'
    http = GitHub([], {url: Response(status=302, location=bad_host)})
    with pytest.raises(ValueError, match='Untrusted'):
        updates._write_verified(http, updates.Asset('1.0.12', url, 'a' * 64, 3), io.BytesIO())
    assert http.calls == [url]


def test_download_requires_exact_digest_and_size_even_from_github():
    release_meta = release('1.0.12', asset('1.0.12', 'file.exe', b'original'))
    candidate = updates.release_asset(release_meta, 'file.exe')
    target = 'https://release-assets.githubusercontent.com/example'
    base = {candidate.url: Response(status=302, location=target)}
    for content in (b'bad hash', b'short', b'too long at all'):
        with pytest.raises(ValueError):
            updates._write_verified(GitHub([], {**base, target: Response(content)}), candidate, io.BytesIO())
    output = io.BytesIO()
    updates._write_verified(GitHub([], {**base, target: Response(b'original')}), candidate, output)
    assert output.getvalue() == b'original'


def test_public_status_is_versioned_and_cached_on_catalog_failure(monkeypatch):
    app = FastAPI()
    app.include_router(updates.router)
    client = TestClient(app)
    info = updates.AndroidUpdate('1.0.100', f'{updates.ASSET_ROOT}v1.0.100/Kharazmi-1.0.100.apk', 'a' * 64, 10, 101)
    monkeypatch.setenv('KHARAZMI_UPDATES_ENABLED', '1')
    monkeypatch.setattr(updates, '_refresh_at', 0.0)
    monkeypatch.setattr(updates, '_cache', {})
    monkeypatch.setattr(updates, '_session', lambda: GitHub([]))
    monkeypatch.setattr(updates, 'android_releases', lambda _: {'original': info})
    assert client.get('/updates/status').json()['android'] is None
    updates.refresh_if_due()
    status = client.get('/updates/status').json()
    assert status['serverVersion'] == VERSION and status['android']['versionCode'] == 101
    assert client.get('/updates/status?channel=redesign').json()['android'] is None
    assert client.get('/updates/status?channel=bad').status_code == 400
    assert client.post('/updates/status').status_code == 405
    monkeypatch.setattr(updates, '_refresh_at', 0.0)

    def fail(_):
        raise ValueError('offline')

    monkeypatch.setattr(updates, 'android_releases', fail)
    updates.refresh_if_due()
    assert client.get('/updates/status').json() == status
    monkeypatch.setenv('KHARAZMI_UPDATES_ENABLED', '0')
    assert client.get('/updates/status').json()['android'] is None


def test_installed_version_and_update_gate_contracts():
    edition = Path(__file__).resolve().parents[2]
    windows = edition / 'scripts/windows'
    installer = (windows / 'KharazmiServer.iss').read_text(encoding='utf-8-sig')
    assert f'#define MyAppVersion "{VERSION}"' in installer
    assert 'CurrentVersion\\Run' in installer and 'runasoriginaluser' in installer
    ps = (windows / 'UpdateNotifier.ps1').read_text(encoding='utf-8-sig')
    assert ps.index('Assert-PrivateDataRoot\n') < ps.index('download-update') < ps.index("-FilePath (Join-Path $staging 'server-update.exe')")
    assert '$form.ControlBox = $false' in ps and '-Verb RunAs' in ps
    main = edition / 'KharazmiAdmin/app/src/main'
    app_sources = main / 'java/com/example/kharazmiadmin'
    gate = (app_sources / 'AndroidUpdates.kt').read_text()
    assert gate.count('.setCancelable(false)') == 2
    assert gate.index('corroborate(latest)') < gate.index('putString(BuildConfig.UPDATE_CHANNEL')
    assert 'signer == signers(incoming)' in gate and 'version == entry.versionCode.toLong()' in gate
    assert 'Intent.FLAG_GRANT_READ_URI_PERMISSION' in gate and 'Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES' in gate
    assert 'checkAppUpdate()' in (app_sources / 'BaseActivity.kt').read_text()
    assert f'buildConfigString("{CHANNEL}")' in (main.parents[1] / 'build.gradle.kts').read_text()


def test_server_only_release_does_not_replace_the_android_candidate():
    version = '1.0.12'
    content = b'{"schema":1,"version":"1.0.12","android":{"original":13}}'
    manifest = asset(version, 'kharazmi-update.json', content)
    apk = asset(version, f'Kharazmi-{version}.apk', b'android-package')
    installer = asset('1.0.13', 'KharazmiServer-Update.exe', b'server-package')
    http = GitHub([release('1.0.13', installer), release(version, manifest, apk)],
                  {manifest['browser_download_url']: Response(content)})
    assert updates.windows_release(http, version, 'original').version == '1.0.13'
    assert updates.android_releases(http)['original'].version == version


def test_logon_and_manual_update_have_separate_console_and_window_controls():
    windows = Path(__file__).resolve().parents[2] / 'scripts/windows'
    installer = (windows / 'KharazmiServer.iss').read_text(encoding='utf-8-sig')
    run_entry = next(line for line in installer.splitlines() if 'ValueName: "KharazmiServerUpdateNotifier"' in line)
    assert 'KharazmiUpdateNotifier.exe' in run_entry and '-WindowStyle Hidden' not in run_entry
    assert 'Parameters: "--check"' in installer
    launcher = (windows / 'KharazmiUpdateNotifier.cs').read_text(encoding='utf-8-sig')
    assert 'CreateNoWindow = true' in launcher and 'WindowStyle' not in launcher
    script = (windows / 'UpdateNotifier.ps1').read_text(encoding='utf-8-sig')
    assert '-Verb RunAs -WindowStyle Hidden -PassThru' in script
    assert 'ShowInTaskbar = $true' in script and 'ProgressBar' in script
    assert '$wake.Set()' in script and '$wake.WaitOne([TimeSpan]::FromMinutes(15))' in script


def test_combined_release_advertises_only_the_matching_edition():
    version = '1.0.15'
    manifest_data = b'{"schema":1,"version":"1.0.15","android":{"original":14,"redesign":14}}'
    manifest = asset(version, 'kharazmi-update.json', manifest_data)
    installers = {channel: asset(version, filename, channel.encode()) for channel, filename in {
        'original': 'KharazmiServer-Update.exe', 'redesign': 'KharazmiServer-Redesign-Update.exe',
    }.items()}
    apks = {channel: asset(version, name, channel.encode()) for channel, name in {
        'original': f'Kharazmi-{version}.apk', 'redesign': f'Kharazmi-Redesign-{version}.apk',
    }.items()}
    response = release(version, manifest, *installers.values(), *apks.values())
    http = GitHub([response], {manifest['browser_download_url']: Response(manifest_data)})
    android = updates.android_releases(http)
    for channel, old_version in [('original', '1.0.14'), ('redesign', '1.0.7')]:
        installer = updates.windows_release(http, old_version, channel)
        assert installer.version == version and installer.url == installers[channel]['browser_download_url']
        assert android[channel].url == apks[channel]['browser_download_url'] and android[channel].versionCode == 14
        assert updates.windows_release(http, version, channel) is None
