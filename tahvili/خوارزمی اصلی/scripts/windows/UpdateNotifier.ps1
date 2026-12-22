param([switch]$Install, [ValidatePattern('^[0-9]{1,6}(\.[0-9]{1,6}){2}$')][string]$Version, [switch]$Once)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$adminSid = 'S-1-5-32-544'
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
$elevated = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $elevated -and -not ($identity.Groups.Value -contains $adminSid)) { exit 0 }
$data = Join-Path ([Environment]::GetFolderPath('CommonApplicationData')) 'KharazmiServer'
$server = Join-Path $PSScriptRoot 'KharazmiServer\KharazmiServer.exe'
$approvedInstall = Join-Path ([Environment]::GetFolderPath('ProgramFiles')) 'KharazmiServer'
if ([IO.Path]::GetFullPath($PSScriptRoot) -ine $approvedInstall) { exit 1 }
foreach ($path in @($PSScriptRoot, (Split-Path -Parent $server), $server, $PSCommandPath)) {
    if ((Get-Item -LiteralPath $path).Attributes -band [IO.FileAttributes]::ReparsePoint) { exit 1 }
}
$psExe = Join-Path $PSHOME 'powershell.exe'
$notifierPath = $PSCommandPath

function Assert-PrivateDataRoot {
    $item = Get-Item -LiteralPath $data
    if (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw 'Unsafe data directory.'
    }
    $acl = Get-Acl -LiteralPath $data
    if (-not $acl.AreAccessRulesProtected) { throw 'Data directory is not private.' }
    foreach ($entry in $acl.Access) {
        if ($entry.AccessControlType -eq [Security.AccessControl.AccessControlType]::Allow -and
            $entry.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value -notin @($adminSid, 'S-1-5-18')) {
            throw 'Data directory is not private.'
        }
    }
}

if ($Install) {
    if (-not $elevated -or -not $Version) { exit 1 }
    $staging = $null
    $mutex = [Threading.Mutex]::new($false, 'Global\KharazmiServerVerifiedUpdate')
    $held = $false
    try {
        try { $held = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $held = $true }
        if (-not $held) { exit 1 }
        Assert-PrivateDataRoot
        $staging = Join-Path $data ('update-' + [Guid]::NewGuid().ToString('N'))
        New-Item -Path $staging -ItemType Directory | Out-Null
        & $server --data-dir $staging --update-version $Version download-update
        if ($LASTEXITCODE -ne 0) { throw 'Download or verification failed.' }
        $process = Start-Process -FilePath (Join-Path $staging 'server-update.exe') -ArgumentList '/SILENT','/NORESTART' -PassThru -Wait
        exit $process.ExitCode
    } catch {
        exit 1
    } finally {
        if ($staging) { Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue }
        if ($held) { $mutex.ReleaseMutex() }
        $mutex.Dispose()
    }
}

function Show-UpdatePrompt([string]$ReleaseVersion) {
    $form = New-Object Windows.Forms.Form
    $form.Text = 'به‌روزرسانی سرور خوارزمی'
    $form.ClientSize = New-Object Drawing.Size(490, 178)
    $form.StartPosition = 'CenterScreen'
    $form.FormBorderStyle = 'FixedDialog'
    $form.RightToLeft = 'Yes'
    $form.RightToLeftLayout = $true
    $form.ControlBox = $false
    $form.TopMost = $true
    $label = New-Object Windows.Forms.Label
    $label.Dock = 'Fill'
    $label.Padding = New-Object Windows.Forms.Padding(16)
    $label.TextAlign = 'MiddleCenter'
    $label.Text = "نسخهٔ $ReleaseVersion سرور آماده است.`nپس از تأیید، بسته دانلود و بررسی می‌شود. هنگام نصب، سرویس برای مدت کوتاهی قطع می‌شود."
    $button = New-Object Windows.Forms.Button
    $button.Text = 'دانلود و نصب'
    $button.Dock = 'Bottom'
    $button.Height = 48
    $form.Controls.Add($label)
    $form.Controls.Add($button)
    $form.AcceptButton = $button
    $form.Add_FormClosing({ param($sender, $eventArgs)
        if ($eventArgs.CloseReason -eq 'UserClosing' -and $sender.DialogResult -ne 'OK') { $eventArgs.Cancel = $true }
    })
    $scriptFile = $notifierPath
    $engine = $psExe
    $timer = [Windows.Forms.Timer]::new()
    $timer.Interval = 500
    $state = @{ Process = $null }
    $timer.Add_Tick({
        if ($state.Process -and $state.Process.HasExited) {
            $timer.Stop()
            $code = $state.Process.ExitCode
            $state.Process.Dispose()
            $state.Process = $null
            if ($code -eq 0) { $form.DialogResult = 'OK' }
            else {
                $label.Text = 'به‌روزرسانی انجام نشد. اتصال اینترنت را بررسی کنید یا دوباره تلاش کنید.'
                $button.Enabled = $true
            }
        }
    }.GetNewClosure())
    $button.Add_Click({
        $button.Enabled = $false
        $label.Text = 'در حال دانلود یا نصب؛ پنجرهٔ تأیید ویندوز را بررسی کنید.'
        $label.Refresh()
        try {
            $arguments = '-NoProfile -ExecutionPolicy Bypass -File "{0}" -Install -Version {1}' -f $scriptFile, $ReleaseVersion
            $state.Process = Start-Process -FilePath $engine -ArgumentList $arguments -Verb RunAs -PassThru
            $timer.Start()
        } catch {
            $label.Text = 'به‌روزرسانی انجام نشد. اتصال اینترنت را بررسی کنید یا دوباره تلاش کنید.'
            $button.Enabled = $true
        }
    }.GetNewClosure())
    try { [void]$form.ShowDialog() } finally { $timer.Dispose(); $form.Dispose() }
}

# This runs in the interactive desktop, not in the Windows service session.
$notifier = [Threading.Mutex]::new($false, 'Local\KharazmiServerUpdateNotifier')
$active = $false
try {
    try { $active = $notifier.WaitOne(0) } catch [Threading.AbandonedMutexException] { $active = $true }
    if (-not $active) { exit 0 }
    do {
        if (-not (Test-Path -LiteralPath $server -PathType Leaf)) { break }
        try {
            $payload = & $server --data-dir $data check-update
            if ($LASTEXITCODE -eq 0 -and $payload) {
                $remote = $payload | ConvertFrom-Json
                if ($remote -and $remote.version -match '^[0-9]{1,6}(\.[0-9]{1,6}){2}$') {
                    Show-UpdatePrompt $remote.version
                } elseif ($Once) {
                    [void][Windows.Forms.MessageBox]::Show('سرور به‌روز است.', 'خوارزمی')
                }
            } elseif ($Once) {
                [void][Windows.Forms.MessageBox]::Show('بررسی نسخه انجام نشد. اتصال اینترنت را بررسی کنید.', 'خوارزمی')
            }
        } catch {
            if ($Once) { [void][Windows.Forms.MessageBox]::Show('بررسی نسخه انجام نشد.', 'خوارزمی') }
        }
        if (-not $Once) { Start-Sleep -Seconds 900 }
    } while (-not $Once)
} finally {
    if ($active) { $notifier.ReleaseMutex() }
    $notifier.Dispose()
}
