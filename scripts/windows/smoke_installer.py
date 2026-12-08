"""Exercise a CI-only installer with synthetic files and no real institute DB."""
import hashlib
import os
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import closing
from pathlib import Path

SERVICE = 'KharazmiServer'


def run(*args, timeout=240):
    return subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)


def main():
    if os.name != 'nt':
        raise RuntimeError('Installer smoke test requires Windows')
    setup = Path(sys.argv[1]).resolve()
    if not setup.is_file():
        raise RuntimeError('Test installer not found')
    if run('sc.exe', 'query', SERVICE).returncode == 0:
        raise RuntimeError('Refusing to touch an existing service')
    check = run('powershell.exe', '-NoProfile', '-Command',
                "$ErrorActionPreference = 'Stop'; $p = New-Object -ComObject HNetCfg.FwPolicy2; "
                "if ($p.Rules | Where-Object Name -eq 'Kharazmi Server (Private LAN)') { exit 42 }")
    if check.returncode != 0:
        raise RuntimeError('Refusing to alter an existing firewall rule')
    with tempfile.TemporaryDirectory(prefix='kharazmi-installer-ci-', ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        app, data = root / 'program files fixture', root / 'data dir fixture'
        database, config = data / 'gaj_db.db', data / '.env'
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        args = ['/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', f'/DIR={app}',
                f'/TESTDATADIR={data}', f'/TESTPORT={port}']
        # Exercise a pre-existing synthetic folder with an unsafe explicit ACE.
        data.mkdir()
        if run('icacls.exe', str(data), '/grant', '*S-1-1-0:(OI)(CI)F').returncode:
            raise RuntimeError('Could not prepare synthetic ACL fixture')
        owned = False
        try:
            owned = True
            install = run(str(setup), *args)
            if install.returncode:
                raise RuntimeError('Silent fresh installation failed')
            if not database.is_file() or not config.is_file():
                raise RuntimeError('Fresh installation did not create synthetic data and configuration')
            safe_path = str(data).replace("'", "''")
            acl_script = ("$a = Get-Acl -LiteralPath '" + safe_path + "'; "
                          "$bad = @($a.Access | Where-Object { $_.AccessControlType -eq 'Allow' -and "
                          "$_.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value "
                          "-notin @('S-1-5-18','S-1-5-32-544') }); "
                          "if ($bad.Count -ne 0) { exit 1 } else { exit 0 }")
            if run('powershell.exe', '-NoProfile', '-Command', acl_script).returncode:
                raise RuntimeError('Unexpected data directory permissions')
            with urllib.request.urlopen(f'http://127.0.0.1:{port}/_installer/health', timeout=5) as response:
                if response.status != 200 or b'"ok"' not in response.read():
                    raise RuntimeError('Fresh service health failed')
            script = "(Get-NetTCPConnection -State Listen -LocalPort " + str(port) + " | Select-Object -ExpandProperty LocalAddress) -join ','"
            listen = run('powershell.exe', '-NoProfile', '-Command', script)
            if listen.returncode or listen.stdout.strip() != '127.0.0.1':
                raise RuntimeError('Fresh service was not limited to loopback')
            env_hash = hashlib.sha256(config.read_bytes()).digest()
            with closing(sqlite3.connect(database)) as connection:
                if not connection.execute('SELECT count(*) FROM schema_version').fetchone()[0]:
                    raise RuntimeError('Fresh schema missing')
            # A failed fresh install at health-check has a DB and service but no
            # firewall rule. The same installer retry follows the update path.
            firewall = app / 'firewall.ps1'
            if run('powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(firewall),
                   '-Action', 'Remove', '-Port', str(port),
                   '-ProgramPath', str(app / 'KharazmiServer' / 'KharazmiServer.exe')).returncode:
                raise RuntimeError('Could not prepare interrupted-install firewall fixture')
            update = run(str(setup), *args)
            if update.returncode:
                raise RuntimeError('Silent update failed')
            rule = run('powershell.exe', '-NoProfile', '-Command',
                       "$ErrorActionPreference = 'Stop'; $p = New-Object -ComObject HNetCfg.FwPolicy2; "
                       "($p.Rules | Where-Object Name -eq 'Kharazmi Server (Private LAN)').Profiles")
            if rule.returncode or rule.stdout.strip() != '2':
                raise RuntimeError('Update did not restore the private firewall rule')
            if hashlib.sha256(config.read_bytes()).digest() != env_hash:
                raise RuntimeError('Update modified the configuration')
            if not list((data / 'backups').glob('*.sqlite3')):
                raise RuntimeError('Update did not create a backup')
            service_log = (data / 'logs' / 'service.log').read_text(encoding='utf-8-sig')
            if 'Startup migrations applied=0' not in service_log:
                raise RuntimeError('Update did not report zero migrations')
            uninstaller = app / 'unins000.exe'
            uninstall = run(str(uninstaller), '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', f'/TESTDATADIR={data}')
            if uninstall.returncode:
                raise RuntimeError('Silent uninstall failed')
            if not database.is_file() or not config.is_file():
                raise RuntimeError('Uninstall deleted synthetic data')
            if run('sc.exe', 'query', SERVICE).returncode == 0:
                raise RuntimeError('Uninstall left the service registered')
            # Reproduce a failed fresh installation: config exists but no DB
            # or service. Explicit recovery must preserve the entire config.
            recovery = root / 'recovery fixture'
            recovery.mkdir()
            if run('icacls.exe', str(recovery), '/reset').returncode:
                raise RuntimeError('Could not reset synthetic recovery ACL')
            if run('icacls.exe', str(recovery), '/inheritance:r', '/grant:r',
                   '*S-1-5-18:(OI)(CI)F', '*S-1-5-32-544:(OI)(CI)F').returncode:
                raise RuntimeError('Could not secure synthetic recovery fixture')
            (recovery / 'logs').mkdir()
            recovery_config = recovery / '.env'
            recovery_config.write_text('ENV=production\nDATABASE_URL=sqlite:///' +
                (recovery.resolve() / 'gaj_db.db').as_posix() + '\nJWT_SECRET_KEY=synthetic-recovery-key\nPORT=8000\n', encoding='utf-8')
            before = hashlib.sha256(recovery_config.read_bytes()).digest()
            helper = Path(__file__).resolve().parent / 'setup-helper.ps1'
            result = run('powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(helper),
                         '-Action', 'Prepare', '-DataDir', str(recovery), '-AppDir', str(app),
                         '-Update', 'false', '-Port', '8000', '-ResumeConfig')
            if result.returncode or hashlib.sha256(recovery_config.read_bytes()).digest() != before:
                state = recovery / 'logs' / 'setup-state.log'
                if state.is_file():
                    for line in state.read_text(encoding='utf-8', errors='replace').splitlines()[-10:]:
                        if line.startswith('Failed phase: ') and all(c.isalnum() or c in ' -:' for c in line):
                            print(f'::error::{line}')
                # The disposable fixture contains only a synthetic database path;
                # never print the other config lines or any password/secret.
                for line in recovery_config.read_text(encoding='utf-8').splitlines():
                    if line.startswith('DATABASE_URL='):
                        print('::error::Synthetic fixture database URL: ' + line)
                fixture_path = str(recovery).replace("'", "''")
                diag = ("$d=[IO.Path]::GetFullPath('" + fixture_path + "').TrimEnd([char]92); "
                        "$p=Join-Path $d 'gaj_db.db'; "
                        "'DATABASE_URL=sqlite:///' + $p.Replace([char]92,[char]47)")
                observed = run('powershell.exe', '-NoProfile', '-Command', diag)
                for line in observed.stdout.splitlines():
                    if line.startswith('DATABASE_URL='):
                        print('::error::Synthetic expected database URL: ' + line)
                raise RuntimeError('Interrupted-install recovery failed or changed configuration')
            if (recovery / 'gaj_db.db').exists():
                raise RuntimeError('Recovery unexpectedly created a database')
            owned = False
            print('Installer smoke passed: fresh localhost, update, preserved uninstall and safe interrupted-install recovery')
        except Exception:
            state = data / 'logs' / 'setup-state.log'
            if state.is_file():
                for line in state.read_text(encoding='utf-8', errors='replace').splitlines()[-20:]:
                    if line.startswith('Failed phase: ') and all(c.isalnum() or c in ' -:' for c in line):
                        print(f'::error::{line}')
            raise
        finally:
            if owned:
                run('sc.exe', 'stop', SERVICE)
                # Only this isolated runner/test owns the named service.
                deadline = time.monotonic() + 60
                while time.monotonic() < deadline:
                    status = run('sc.exe', 'query', SERVICE)
                    if status.returncode != 0 or 'STOPPED' in status.stdout:
                        break
                    time.sleep(0.5)
                run('sc.exe', 'delete', SERVICE)
                firewall = Path(__file__).resolve().parent / 'firewall.ps1'
                run('powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(firewall),
                    '-Action', 'Remove', '-Port', str(port), '-ProgramPath', str(app / 'KharazmiServer' / 'KharazmiServer.exe'))


if __name__ == '__main__':
    main()
