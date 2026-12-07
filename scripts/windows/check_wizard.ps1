# Parse with the actual installed Windows PowerShell 5.1, without displaying UI.
$ErrorActionPreference = 'Stop'
$tokens = $null
$parseErrors = $null
$path = (Resolve-Path (Join-Path $PSScriptRoot 'AdminWizard.ps1')).Path
[System.Management.Automation.Language.Parser]::ParseFile($path, [ref]$tokens, [ref]$parseErrors) | Out-Null
if ($parseErrors.Count -ne 0) { throw 'Administrator wizard has a PowerShell syntax error.' }
Write-Host 'Administrator wizard parsed under Windows PowerShell 5.1.'
