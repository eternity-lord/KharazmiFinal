# Only manage an explicitly owned, private-profile inbound rule.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][ValidateSet('Ensure','Remove')][string]$Action,
    [Parameter(Mandatory=$true)][ValidateRange(1, 65535)][int]$Port,
    [Parameter(Mandatory=$true)][string]$ProgramPath,
    [ValidatePattern('^KharazmiServer(-CI-[0-9]+)?$')][string]$RuleName = 'KharazmiServer'
)
$ErrorActionPreference = 'Stop'
$existing = Get-NetFirewallRule -Name $RuleName -ErrorAction SilentlyContinue
if ($existing -and $existing.DisplayGroup -ne 'KharazmiServer') {
    throw 'Refusing to change a firewall rule not owned by KharazmiServer.'
}
if ($Action -eq 'Ensure') {
    if (-not (Test-Path -LiteralPath $ProgramPath -PathType Leaf)) {
        throw 'The server executable does not exist.'
    }
    if ($existing) { $existing | Remove-NetFirewallRule -ErrorAction Stop }
    New-NetFirewallRule -Name $RuleName -DisplayName 'Kharazmi Server (Private LAN)' `
        -Group KharazmiServer -Direction Inbound -Action Allow -Profile Private `
        -Protocol TCP -LocalPort $Port -Program $ProgramPath -EdgeTraversalPolicy Block `
        -ErrorAction Stop | Out-Null
} elseif ($existing) {
    $existing | Remove-NetFirewallRule -ErrorAction Stop
}
