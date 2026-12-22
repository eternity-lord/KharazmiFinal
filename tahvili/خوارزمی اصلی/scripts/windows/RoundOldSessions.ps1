param([switch]$Worker, [ValidatePattern('^[0-9a-f]{64}$')][string]$Confirmation, [switch]$UiSmoke)
$ErrorActionPreference = 'Stop'
$WarningPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$principal = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { exit 1 }
$server = Join-Path $PSScriptRoot 'KharazmiServer\KharazmiServer.exe'
$data = Join-Path ([Environment]::GetFolderPath('CommonApplicationData')) 'KharazmiServer'
if ($UiSmoke -and ($env:GITHUB_ACTIONS -ne 'true' -or $Worker -or $Confirmation)) { exit 1 }
$scriptFile = $PSCommandPath
if ($Worker) {
    $restart = $false
    $code = 1
    try {
        $arguments = @('--data-dir', $data)
        if ($Confirmation) {
            $service = Get-Service -Name 'KharazmiServer'
            if ($service.Status -eq 'Running') {
                $restart = $true
                Stop-Service -Name 'KharazmiServer'
                $service.WaitForStatus('Stopped', [TimeSpan]::FromSeconds(35))
            } elseif ($service.Status -ne 'Stopped') {
                throw 'Service is busy.'
            }
            $arguments += @('--confirm-rounding', $Confirmation)
        }
        & $server @arguments round-old-sessions
        $code = $LASTEXITCODE
    } catch {
        [Console]::Error.WriteLine('Rounding did not finish.')
    } finally {
        if ($restart) {
            try {
                Start-Service -Name 'KharazmiServer'
                $service.WaitForStatus('Running', [TimeSpan]::FromSeconds(35))
            } catch {
                [Console]::Error.WriteLine('RESTART_FAILED')
                $code = 2
            }
        }
    }
    exit $code
}

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[Windows.Forms.Application]::EnableVisualStyles()
$form = [Windows.Forms.Form]::new()
$form.Text = 'اصلاح مبلغ جلسات قبلی خوارزمی'
$form.ClientSize = [Drawing.Size]::new(700, 474)
$form.MinimumSize = [Drawing.Size]::new(520, 360)
$form.StartPosition = 'CenterScreen'
$form.RightToLeft = 'Yes'
$form.RightToLeftLayout = $true
$form.AutoScaleMode = 'Dpi'
$layout = [Windows.Forms.TableLayoutPanel]::new()
$layout.Dock = 'Fill'
$layout.Padding = [Windows.Forms.Padding]::new(14)
$layout.ColumnCount = 1
$layout.RowCount = 3
[void]$layout.RowStyles.Add([Windows.Forms.RowStyle]::new('AutoSize'))
[void]$layout.RowStyles.Add([Windows.Forms.RowStyle]::new('Percent', 100))
[void]$layout.RowStyles.Add([Windows.Forms.RowStyle]::new('AutoSize'))
$status = [Windows.Forms.Label]::new()
$status.AutoSize = $true
$status.Padding = [Windows.Forms.Padding]::new(0, 8, 0, 12)
$status.Text = 'پیش‌نمایش چیزی را تغییر نمی‌دهد. فقط پس از تأیید شما بکاپ و اصلاح انجام می‌شود.'
$details = [Windows.Forms.TextBox]::new()
$details.Multiline = $true
$details.ScrollBars = 'Vertical'
$details.ReadOnly = $true
$details.Dock = 'Fill'
$details.TextAlign = 'Right'
$buttons = [Windows.Forms.FlowLayoutPanel]::new()
$buttons.AutoSize = $true
$buttons.Dock = 'Fill'
$preview = [Windows.Forms.Button]::new()
$preview.Text = 'پیش‌نمایش'
$apply = [Windows.Forms.Button]::new()
$apply.Text = 'بکاپ و اعمال'
$apply.Enabled = $false
$close = [Windows.Forms.Button]::new()
$close.Text = 'بستن'
foreach ($button in @($preview, $apply, $close)) { $button.AutoSize = $true; $buttons.Controls.Add($button) }
$layout.Controls.Add($status, 0, 0)
$layout.Controls.Add($details, 0, 1)
$layout.Controls.Add($buttons, 0, 2)
$form.Controls.Add($layout)
$form.AcceptButton = $preview
$state = @{ Process = $null; Token = $null; Applying = $false; Out = $null; Err = $null }
$timer = [Windows.Forms.Timer]::new()
$timer.Interval = 250

function Start-Review([string]$Token) {
    $start = [Diagnostics.ProcessStartInfo]::new()
    $start.FileName = Join-Path $PSHOME 'powershell.exe'
    $start.Arguments = '-NoProfile -ExecutionPolicy Bypass -File "{0}" -Worker' -f $scriptFile
    if ($Token -match '^[0-9a-f]{64}$') { $start.Arguments += ' -Confirmation ' + $Token }
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.StandardOutputEncoding = [Text.Encoding]::UTF8
    $start.StandardErrorEncoding = [Text.Encoding]::UTF8
    $state.Process = [Diagnostics.Process]::Start($start)
    $state.Out = $state.Process.StandardOutput.ReadToEndAsync()
    $state.Err = $state.Process.StandardError.ReadToEndAsync()
    $state.Applying = [bool]$Token
    $state.Token = $null
    $preview.Enabled = $apply.Enabled = $close.Enabled = $false
    $status.Text = if ($Token) { 'در حال پشتیبان‌گیری و اصلاح؛ صبر کنید.' } else { 'در حال بررسی هزینه‌های قدیمی…' }
    $timer.Start()
}

$timer.Add_Tick({
    if (-not $state.Process.HasExited -or -not $state.Out.IsCompleted -or -not $state.Err.IsCompleted) { return }
    $timer.Stop()
    $code = $state.Process.ExitCode
    $state.Process.Dispose()
    $state.Process = $null
    $preview.Enabled = $close.Enabled = $true
    try {
        if ($code -eq 2) { $status.Text = 'راه‌اندازی دوبارهٔ سرویس تأیید نشد. سرویس خوارزمی را در ویندوز بررسی کنید.'; return }
        if ($code -ne 0) { throw 'Worker failed' }
        $report = $state.Out.Result | ConvertFrom-Json
        $ready = @($report.sessions | Where-Object { $_.status -eq 'ready' })
        $skipped = @($report.sessions | Where-Object { $_.status -eq 'manual_review' })
        $lines = [Collections.Generic.List[string]]::new()
        if ($state.Applying) {
            $status.Text = 'اصلاح انجام شد.'
            $lines.Add(('کیف پول‌های به‌روزشده: {0} — نسخهٔ پشتیبان: {1}' -f $report.students_updated, $report.backup))
        } else {
            $status.Text = if ($ready.Count) { 'مبلغ‌های پیشنهادی را بررسی کنید؛ هنوز چیزی تغییر نکرده است.' } else { 'جلسه‌ای برای اصلاح خودکار پیدا نشد.' }
            $state.Token = $report.confirmation
            $apply.Enabled = $ready.Count -gt 0 -and $state.Token -match '^[0-9a-f]{64}$'
        }
        $lines.Add(('جلسهٔ قابل اصلاح: {0} | نیازمند بررسی: {1} | هزینهٔ بدون جلسه: {2}' -f $ready.Count, $skipped.Count, $report.unlinked_charges_for_manual_review))
        foreach ($item in @($report.sessions)) {
            if ($null -eq $item) { continue }
            if ($item.status -eq 'ready') {
                $before = ($item.before | Measure-Object -Sum).Sum
                $after = ($item.after | Measure-Object -Sum).Sum
                $lines.Add(('جلسهٔ {0} — قبلی: {1:N0} | جدید: {2:N0} | اختلاف: {3:+#,0;-#,0;0} تومان' -f $item.session_code, $before, $after, $item.difference))
                foreach ($charge in $item.charges) {
                    $lines.Add(('  دانش‌آموز {0}: {1:N0} ← {2:N0} تومان' -f $charge.student_id, (($charge.before | Measure-Object -Sum).Sum), (($charge.after | Measure-Object -Sum).Sum)))
                }
            } else {
                $lines.Add(('شناسهٔ جلسه {0}: اصلاح خودکار نمی‌شود (تسویه یا اطلاعات نیازمند بررسی).' -f $item.session_id))
            }
        }
        $details.Lines = $lines.ToArray()
        if ($UiSmoke) {
            if (-not $form.Visible -or -not $apply.Enabled -or -not $details.Text.Contains('937003')) {
                throw 'Unexpected preview window state.'
            }
            [Console]::WriteLine('ROUNDING_PREVIEW_VISIBLE')
            $form.DialogResult = 'OK'
        }
    } catch {
        $status.Text = 'عملیات کامل نشد. پیش‌نمایش تازه بگیرید و وضعیت سرویس را بررسی کنید.'
        if ($UiSmoke) { $form.DialogResult = 'Cancel' }
    }
})
$preview.Add_Click({ try { Start-Review } catch { $status.Text = 'پیش‌نمایش باز نشد.' } })
$apply.Add_Click({
    $decision = [Windows.Forms.MessageBox]::Show($form,
        'فقط جلسه‌های قابل اصلاح ثبت می‌شوند. سرویس برای مدت کوتاهی متوقف می‌شود و ابتدا بکاپ گرفته می‌شود. ادامه می‌دهید؟',
        'تأیید اصلاح', 'YesNo', 'Warning', 'Button2')
    if ($decision -eq 'Yes') { try { Start-Review $state.Token } catch { $status.Text = 'اصلاح شروع نشد.' } }
})
$close.Add_Click({ $form.Close() })
$form.Add_FormClosing({ param($sender, $eventArgs) if ($state.Process) { $eventArgs.Cancel = $true } })
$form.Add_Shown({ $preview.PerformClick() })
try { $dialogResult = $form.ShowDialog() } finally { $timer.Dispose(); $form.Dispose() }
if ($UiSmoke -and $dialogResult -ne 'OK') { exit 1 }
