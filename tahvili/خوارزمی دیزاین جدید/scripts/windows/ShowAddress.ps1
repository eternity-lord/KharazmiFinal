# Show only non-loopback IPv4 addresses and the configured non-secret port.
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    try {
        $args = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', ('"' + $PSCommandPath + '"'))
        $child = Start-Process -FilePath (Join-Path $PSHOME 'powershell.exe') -ArgumentList $args -Verb RunAs -Wait -PassThru
        exit $child.ExitCode
    } catch {
        [Windows.Forms.MessageBox]::Show('برای خواندن تنظیمات دسترسی مدیر ویندوز لازم است.', 'خوارزمی') | Out-Null
        exit 1
    }
}
try {
    $config = Join-Path (Join-Path ([Environment]::GetFolderPath('CommonApplicationData')) 'KharazmiServer') '.env'
    $matches = @(Get-Content -LiteralPath $config | Where-Object { $_ -match '^PORT=([0-9]{1,5})$' })
    if ($matches.Count -ne 1) { throw 'Invalid port configuration.' }
    $port = [int]($matches[0].Substring(5))
    if ($port -lt 1 -or $port -gt 65535) { throw 'Invalid port.' }
    $ips = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction Stop | Where-Object {
        $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' -and $_.IPAddress -ne '0.0.0.0'
    } | Select-Object -ExpandProperty IPAddress -Unique | Sort-Object)
    if ($ips.Count -eq 0) { throw 'No IPv4 address found.' }
    $addresses = ($ips | ForEach-Object { "http://${_}:$port/" }) -join [Environment]::NewLine
    $message = 'گوشی را به همان شبکه خصوصی وصل کنید و یکی از آدرس‌های زیر را در برنامه وارد کنید:' + [Environment]::NewLine + [Environment]::NewLine + $addresses
    [Windows.Forms.MessageBox]::Show($message, 'آدرس سرور خوارزمی') | Out-Null
} catch {
    [Windows.Forms.MessageBox]::Show('آدرس قابل استفاده پیدا نشد؛ وضعیت شبکه و تنظیمات سرور را بررسی کنید.', 'خوارزمی') | Out-Null
    exit 1
}
