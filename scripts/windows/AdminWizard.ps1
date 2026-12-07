# Offline first-admin/password-reset wizard. Credentials are sent only through
# an anonymous child-process pipe, never command-line arguments or files.
[CmdletBinding()]
param([Parameter(Mandatory=$true)][ValidateSet('FirstAdmin','ResetPassword')][string]$Mode)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    try {
        $args = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ('"' + $PSCommandPath + '"'), '-Mode', $Mode)
        $child = Start-Process -FilePath (Join-Path $PSHOME 'powershell.exe') -ArgumentList $args -Verb RunAs -Wait -PassThru
        exit $child.ExitCode
    } catch {
        [Windows.Forms.MessageBox]::Show('برای این عملیات دسترسی مدیر ویندوز لازم است.', 'خوارزمی') | Out-Null
        exit 1
    }
}
$dataDir = Join-Path ([Environment]::GetFolderPath('CommonApplicationData')) 'KharazmiServer'
$serverExe = Join-Path $PSScriptRoot 'KharazmiServer\KharazmiServer.exe'

function Wait-ServerHealth {
    $config = Join-Path $dataDir '.env'
    $portLines = @(Get-Content -LiteralPath $config | Where-Object { $_ -match '^PORT=([0-9]{1,5})$' })
    if ($portLines.Count -ne 1) { throw 'Invalid port configuration.' }
    $port = [int]$portLines[0].Substring(5)
    if ($port -lt 1 -or $port -gt 65535) { throw 'Invalid port.' }
    $deadline = [DateTime]::UtcNow.AddSeconds(180)
    while ([DateTime]::UtcNow -lt $deadline) {
        try {
            $service = Get-Service -Name 'KharazmiServer' -ErrorAction Stop
            if ($service.Status -eq [ServiceProcess.ServiceControllerStatus]::Running) {
                $response = Invoke-WebRequest -Uri ("http://127.0.0.1:{0}/_installer/health" -f $port) -UseBasicParsing -TimeoutSec 2
                if ($response.StatusCode -eq 200 -and $response.Content -match '"status"\s*:\s*"ok"') {
                    $listeners = @(Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction Stop)
                    foreach ($listener in $listeners) {
                        $owner = Get-Process -Id $listener.OwningProcess -ErrorAction SilentlyContinue
                        if ($owner -and $owner.Path -and [IO.Path]::GetFullPath($owner.Path) -ieq [IO.Path]::GetFullPath($serverExe)) { return }
                    }
                }
            }
        } catch { }
        Start-Sleep -Milliseconds 500
    }
    throw 'Server health check failed.'
}
$form = New-Object Windows.Forms.Form
$form.Text = if ($Mode -eq 'FirstAdmin') { 'ساخت مدیر نخست' } else { 'بازنشانی رمز حساب' }
$form.StartPosition = 'CenterScreen'
$form.Size = New-Object Drawing.Size(440, 265)
$form.FormBorderStyle = 'FixedDialog'
$form.MaximizeBox = $false
$form.MinimizeBox = $false
$form.RightToLeft = 'Yes'
$form.RightToLeftLayout = $true
$font = New-Object Drawing.Font('Tahoma', 9)
$form.Font = $font
function Add-Label($text, $y) {
    $label = New-Object Windows.Forms.Label
    $label.Text = $text
    $label.Location = New-Object Drawing.Point(245, $y)
    $label.Size = New-Object Drawing.Size(150, 22)
    $form.Controls.Add($label)
}
function Add-TextBox($y) {
    $box = New-Object Windows.Forms.TextBox
    $box.Location = New-Object Drawing.Point(22, $y)
    $box.Size = New-Object Drawing.Size(210, 25)
    $box.RightToLeft = 'No'
    $form.Controls.Add($box)
    return $box
}
Add-Label 'شماره موبایل:' 25
$mobileBox = Add-TextBox 22
Add-Label 'رمز عبور:' 65
$passwordBox = Add-TextBox 62
$passwordBox.UseSystemPasswordChar = $true
Add-Label 'تکرار رمز:' 105
$confirmBox = Add-TextBox 102
$confirmBox.UseSystemPasswordChar = $true
$button = New-Object Windows.Forms.Button
$button.Text = 'تأیید'
$button.Location = New-Object Drawing.Point(205, 155)
$button.Size = New-Object Drawing.Size(90, 30)
$form.Controls.Add($button)
$cancel = New-Object Windows.Forms.Button
$cancel.Text = 'انصراف'
$cancel.Location = New-Object Drawing.Point(100, 155)
$cancel.Size = New-Object Drawing.Size(90, 30)
$cancel.DialogResult = [Windows.Forms.DialogResult]::Cancel
$form.Controls.Add($cancel)
$form.CancelButton = $cancel
$form.AcceptButton = $button
$button.Add_Click({
    $mobile = $mobileBox.Text.Trim()
    $password = $passwordBox.Text
    $confirmation = $confirmBox.Text
    if ([string]::IsNullOrWhiteSpace($mobile) -or $password.Length -lt 8 -or $password -cne $confirmation -or
        $mobile -match '[\r\n]' -or $password -match '[\r\n]') {
        [Windows.Forms.MessageBox]::Show('شماره و رمز را بررسی کنید. رمز باید حداقل ۸ نویسه و تکرار آن یکسان باشد.', 'خوارزمی') | Out-Null
        return
    }
    $wasRunning = $false
    $success = $false
    $button.Enabled = $false
    try {
        $service = Get-Service -Name 'KharazmiServer' -ErrorAction Stop
        $wasRunning = $service.Status -ne [ServiceProcess.ServiceControllerStatus]::Stopped
        if ($wasRunning) {
            Stop-Service -Name 'KharazmiServer' -ErrorAction Stop
            $service.WaitForStatus([ServiceProcess.ServiceControllerStatus]::Stopped, [TimeSpan]::FromSeconds(60))
        }
        if (-not (Test-Path -LiteralPath $serverExe -PathType Leaf)) { throw 'Missing server executable.' }
        $cmd = if ($Mode -eq 'FirstAdmin') { 'first-admin' } else { 'reset-password' }
        $info = New-Object Diagnostics.ProcessStartInfo
        $info.FileName = $serverExe
        $info.Arguments = '--data-dir "' + $dataDir + '" ' + $cmd
        $info.UseShellExecute = $false
        $info.CreateNoWindow = $true
        $info.RedirectStandardInput = $true
        $info.RedirectStandardOutput = $true
        $info.RedirectStandardError = $true
        $info.StandardOutputEncoding = New-Object Text.UTF8Encoding($false)
        $info.StandardErrorEncoding = New-Object Text.UTF8Encoding($false)
        $info.EnvironmentVariables['PYTHONUTF8'] = '1'
        # Windows PowerShell 5.1 has no StandardInputEncoding property. Set
        # a UTF-8 encoding without BOM while the redirected pipe is created.
        $previousEncoding = [Console]::InputEncoding
        try {
            [Console]::InputEncoding = New-Object Text.UTF8Encoding($false)
            $process = [Diagnostics.Process]::Start($info)
        } finally {
            [Console]::InputEncoding = $previousEncoding
        }
        $stdout = $process.StandardOutput.ReadToEndAsync()
        $stderr = $process.StandardError.ReadToEndAsync()
        $process.StandardInput.WriteLine($mobile)
        if ($Mode -eq 'ResetPassword') { $process.StandardInput.WriteLine('YES') }
        $process.StandardInput.WriteLine($password)
        $process.StandardInput.WriteLine($confirmation)
        $process.StandardInput.Close()
        if (-not $process.WaitForExit(120000)) {
            $process.Kill()
            $process.WaitForExit()
            throw 'Account operation timed out.'
        }
        $stdout.Wait()
        $stderr.Wait()
        if ($process.ExitCode -ne 0) { throw 'Account operation failed.' }
        $success = $true
    } catch {
        # Do not display exception text or captured process output: it can contain input.
        [Windows.Forms.MessageBox]::Show('عملیات ناموفق بود. اطلاعات، وجود حساب و وضعیت سرور را بررسی کنید.', 'خوارزمی') | Out-Null
    } finally {
        $passwordBox.Clear()
        $confirmBox.Clear()
        $password = $null
        $confirmation = $null
        if ($wasRunning -or ($success -and $Mode -eq 'FirstAdmin')) {
            try {
                Start-Service -Name 'KharazmiServer' -ErrorAction Stop
                (Get-Service -Name 'KharazmiServer').WaitForStatus([ServiceProcess.ServiceControllerStatus]::Running, [TimeSpan]::FromSeconds(60))
                Wait-ServerHealth
            } catch {
                $success = $false
                [Windows.Forms.MessageBox]::Show(('راه‌اندازی سرویس ناموفق بود. در صورت ایجاد پشتیبان، این پوشه را بررسی کنید: ' + (Join-Path $dataDir 'backups')), 'خوارزمی') | Out-Null
            }
        }
        $button.Enabled = $true
    }
    if ($success) {
        [Windows.Forms.MessageBox]::Show('عملیات انجام شد. نسخه پشتیبان کنار دیتابیس نگهداری می‌شود.', 'خوارزمی') | Out-Null
        $form.DialogResult = [Windows.Forms.DialogResult]::OK
        $form.Close()
    }
})
$form.Add_Shown({ $mobileBox.Focus() })
try {
    if ($form.ShowDialog() -eq [Windows.Forms.DialogResult]::OK) { exit 0 }
    exit 1
} finally {
    $passwordBox.Clear()
    $confirmBox.Clear()
    $form.Dispose()
    $font.Dispose()
}
