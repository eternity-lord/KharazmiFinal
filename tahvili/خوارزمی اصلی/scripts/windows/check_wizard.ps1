# Parse with the actual installed Windows PowerShell 5.1, without displaying UI.
$ErrorActionPreference = 'Stop'
$tokens = $null
$parseErrors = $null
foreach ($name in @('AdminWizard.ps1','ShowAddress.ps1','setup-helper.ps1','firewall.ps1','UpdateNotifier.ps1','RoundOldSessions.ps1')) {
    $path = (Resolve-Path (Join-Path $PSScriptRoot $name)).Path
    [System.Management.Automation.Language.Parser]::ParseFile($path, [ref]$tokens, [ref]$parseErrors) | Out-Null
    if ($parseErrors.Count -ne 0) { throw 'Windows UI script has a PowerShell syntax error.' }
}
Write-Host 'Administrator wizard parsed under Windows PowerShell 5.1.'
