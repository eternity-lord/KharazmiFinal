"""Verify the production launcher displays WinForms without opening a console on Windows CI."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

PROBE = r'''
param([switch]$Once)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type @"
using System;
using System.Runtime.InteropServices;
public static class NotifierProbe {
    [DllImport("kernel32.dll")] public static extern IntPtr GetConsoleWindow();
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
}
"@
$form = [Windows.Forms.Form]::new()
$form.Text = 'Kharazmi updater window fixture'
$form.ShowInTaskbar = $true
$timer = [Windows.Forms.Timer]::new()
$timer.Interval = 200
$timer.Add_Tick({
    $timer.Stop()
    $result = if ([NotifierProbe]::GetConsoleWindow() -eq [IntPtr]::Zero -and [NotifierProbe]::IsWindowVisible($form.Handle)) {
        if ($Once) { 'visible-consoleless-check' } else { 'visible-consoleless-startup' }
    } else { 'invalid-window-state' }
    Set-Content -LiteralPath (Join-Path $PSScriptRoot 'window-probe.txt') -Value $result -Encoding ascii
    $form.Close()
})
$form.Add_Shown({ $timer.Start() })
try { [void]$form.ShowDialog() } finally { $timer.Dispose(); $form.Dispose() }
'''


def main() -> None:
    if os.name != 'nt' or os.environ.get('GITHUB_ACTIONS') != 'true':
        raise RuntimeError('Requires a Windows CI runner')
    launcher = Path(sys.argv[1]).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix='notifier consoleless smoke ', ignore_cleanup_errors=True) as folder:
        directory = Path(folder)
        exe = Path(shutil.copy2(launcher, directory))
        (directory / 'UpdateNotifier.ps1').write_text(PROBE, encoding='utf-8-sig')
        marker = directory / 'window-probe.txt'
        for args, expected in (([], 'visible-consoleless-startup'), (['--check'], 'visible-consoleless-check')):
            subprocess.run([str(exe), *args], timeout=12, check=True)
            deadline = time.monotonic() + 18
            while not marker.is_file() and time.monotonic() < deadline:
                time.sleep(0.2)
            if not marker.is_file() or marker.read_text(encoding='ascii').strip() != expected:
                raise RuntimeError(f'Launcher failed to show a console-free window in {expected} mode')
            marker.unlink()
        print('Verified visible WinForms windows with no console in startup and manual modes.')


if __name__ == '__main__':
    main()
