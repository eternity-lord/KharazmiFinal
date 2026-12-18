# Only manage an explicitly owned, private-profile inbound rule.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][ValidateSet('Ensure','Remove')][string]$Action,
    [Parameter(Mandatory=$true)][ValidateRange(1, 65535)][int]$Port,
    [Parameter(Mandatory=$true)][string]$ProgramPath,
    [ValidatePattern('^KharazmiServer(-CI-[0-9]+)?$')][string]$RuleName = 'KharazmiServer'
)
$ErrorActionPreference = 'Stop'
# COM addresses rules by display name. Reuse the previous production display
# name so updates and uninstalls can manage the same rule without the CIM provider.
$displayName = if ($RuleName -eq 'KharazmiServer') { 'Kharazmi Server (Private LAN)' } else { $RuleName }
$group = 'KharazmiServer'
$policy = New-Object -ComObject HNetCfg.FwPolicy2
$rules = $policy.Rules
$existing = @($rules | Where-Object { $_.Name -ieq $displayName })
if ($existing.Count -gt 1 -or ($existing.Count -eq 1 -and $existing[0].Grouping -cne $group)) {
    throw 'Refusing to change an ambiguous or unowned firewall rule.'
}
if ($Action -eq 'Ensure') {
    if (-not (Test-Path -LiteralPath $ProgramPath -PathType Leaf)) {
        throw 'The server executable does not exist.'
    }
    $rule = New-Object -ComObject HNetCfg.FWRule
    $rule.Name = $displayName
    $rule.Grouping = $group
    $rule.Profiles = 2     # NET_FW_PROFILE2_PRIVATE
    $rule.Direction = 1    # NET_FW_RULE_DIR_IN
    $rule.Action = 1       # NET_FW_ACTION_ALLOW
    $rule.Protocol = 6     # NET_FW_IP_PROTOCOL_TCP (must precede LocalPorts)
    $rule.LocalPorts = [string]$Port
    $rule.ApplicationName = [IO.Path]::GetFullPath($ProgramPath)
    $rule.EdgeTraversal = $false
    $rule.Enabled = $true
    if ($existing.Count -eq 1) { $rules.Remove($displayName) }
    $rules.Add($rule)
} elseif ($existing.Count -eq 1) {
    $rules.Remove($displayName)
}
