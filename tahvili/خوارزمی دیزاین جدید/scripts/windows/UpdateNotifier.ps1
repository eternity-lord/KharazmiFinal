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
    $form.ClientSize = New-Object Drawing.Size(540, 222)
    $form.AutoScaleMode = [Windows.Forms.AutoScaleMode]::Dpi
    $form.ShowInTaskbar = $true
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
    $progress = New-Object Windows.Forms.ProgressBar
    $progress.Dock = 'Bottom'
    $progress.Height = 12
    $progress.Style = 'Marquee'
    $progress.MarqueeAnimationSpeed = 25
    $progress.Visible = $false
    $form.Controls.Add($label)
    $form.Controls.Add($progress)
    $form.Controls.Add($button)
    $form.AcceptButton = $button
    $form.Add_FormClosing({ param($sender, $eventArgs)
        if ($eventArgs.CloseReason -eq 'UserClosing' -and $sender.DialogResult -ne 'OK') { $eventArgs.Cancel = $true }
    })
    $form.Add_Shown({ param($sender, $eventArgs) $sender.Activate() })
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
            $progress.Visible = $false
            if ($code -eq 0) { $form.DialogResult = 'OK' }
            else {
                $label.Text = 'به‌روزرسانی انجام نشد. اتصال اینترنت را بررسی کنید یا دوباره تلاش کنید.'
                $button.Enabled = $true
            }
        }
    }.GetNewClosure())
    $button.Add_Click({
        $button.Enabled = $false
        $progress.Visible = $true
        $label.Text = 'پس از تأیید ویندوز، بسته دانلود و بررسی می‌شود و سپس نصب انجام می‌گیرد. این پنجره را باز بگذارید.'
        $label.Refresh()
        try {
            $arguments = '-NoProfile -ExecutionPolicy Bypass -File "{0}" -Install -Version {1}' -f $scriptFile, $ReleaseVersion
            $state.Process = Start-Process -FilePath $engine -ArgumentList $arguments -Verb RunAs -WindowStyle Hidden -PassThru
            $timer.Start()
        } catch {
            $progress.Visible = $false
            $label.Text = 'دانلود و نصب آغاز نشد. تأیید ویندوز را بررسی کنید و دوباره تلاش کنید.'
            $button.Enabled = $true
        }
    }.GetNewClosure())
    try { return ($form.ShowDialog() -eq [Windows.Forms.DialogResult]::OK) } finally { $timer.Dispose(); $form.Dispose() }
}

# The Start Menu shortcut can wake the already-running notifier in this desktop.
$wake = [Threading.EventWaitHandle]::new($false, [Threading.EventResetMode]::AutoReset, 'Local\KharazmiServerUpdateCheckNow')
$notifier = [Threading.Mutex]::new($false, 'Local\KharazmiServerUpdateNotifier')
$active = $false
try {
    try { $active = $notifier.WaitOne(0) } catch [Threading.AbandonedMutexException] { $active = $true }
    if (-not $active) {
        if ($Once) { [void]$wake.Set() }
        exit 0
    }
    $interactiveCheck = [bool]$Once
    do {
        if (-not (Test-Path -LiteralPath $server -PathType Leaf)) { break }
        try {
            $payload = & $server --data-dir $data check-update 2>$null
            if ($LASTEXITCODE -ne 0 -or -not $payload) { throw 'Update check failed.' }
            $remote = $payload | ConvertFrom-Json
            if ($remote -and $remote.version -match '^[0-9]{1,6}(\.[0-9]{1,6}){2}$') {
                if (Show-UpdatePrompt $remote.version) {
                    [void][Windows.Forms.MessageBox]::Show('نسخهٔ جدید سرور نصب شد.', 'خوارزمی')
                }
            } elseif ($interactiveCheck) {
                [void][Windows.Forms.MessageBox]::Show('آپدیت جدیدی برای این سرور یافت نشد.', 'خوارزمی')
            }
        } catch {
            if ($interactiveCheck) {
                [void][Windows.Forms.MessageBox]::Show('بررسی نسخه انجام نشد. اتصال اینترنت را بررسی کنید و دوباره تلاش کنید.', 'خوارزمی')
            }
        }
        if (-not $Once) { $interactiveCheck = $wake.WaitOne([TimeSpan]::FromMinutes(15)) }
    } while (-not $Once)
} finally {
    if ($active) { $notifier.ReleaseMutex() }
    $notifier.Dispose()
    $wake.Dispose()
}
