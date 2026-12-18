$ErrorActionPreference = 'Stop'
$name = "KharazmiServer-CI-$PID"
$port = 39199
$program = Join-Path $env:WINDIR 'System32\notepad.exe'
$helper = Join-Path $PSScriptRoot 'firewall.ps1'
$policy = New-Object -ComObject HNetCfg.FwPolicy2
$rules = $policy.Rules
function Get-TestRule { $rules | Where-Object Name -eq $name }
if (Get-TestRule) { throw 'Refusing to modify an existing test rule.' }

# Fail if the helper regresses to the customer's broken CIM provider.
function Get-NetFirewallRule { throw 'Synthetic unavailable CIM provider.' }
function New-NetFirewallRule { throw 'Synthetic unavailable CIM provider.' }
function Remove-NetFirewallRule { throw 'Synthetic unavailable CIM provider.' }
try {
    for ($i = 0; $i -lt 2; $i++) {
        & $helper -Action Ensure -RuleName $name -Port $port -ProgramPath $program
        $found = @(Get-TestRule)
        if ($found.Count -ne 1) { throw 'Expected exactly one owned rule.' }
        $rule = $found[0]
        if ($rule.Profiles -ne 2 -or $rule.Direction -ne 1 -or $rule.Action -ne 1 -or
            $rule.Grouping -ne 'KharazmiServer' -or $rule.Protocol -ne 6 -or
            $rule.LocalPorts -ne "$port" -or $rule.ApplicationName -ine $program -or
            $rule.EdgeTraversal -or -not $rule.Enabled) {
            throw 'Firewall rule did not match the required private-only specification.'
        }
    }
    & $helper -Action Remove -RuleName $name -Port $port -ProgramPath $program
    if (Get-TestRule) { throw 'Owned test firewall rule was not removed.' }

    # A same-name rule in a different group is not ours. Keep it disabled.
    $foreign = New-Object -ComObject HNetCfg.FWRule
    $foreign.Name = $name
    $foreign.Grouping = 'Kharazmi CI foreign fixture'
    $foreign.Profiles = 2
    $foreign.Direction = 1
    $foreign.Action = 0
    $foreign.Protocol = 6
    $foreign.LocalPorts = [string]$port
    $foreign.ApplicationName = $program
    $foreign.Enabled = $false
    $rules.Add($foreign)
    foreach ($action in @('Ensure', 'Remove')) {
        $blocked = $false
        try { & $helper -Action $action -RuleName $name -Port $port -ProgramPath $program }
        catch {
            if ($_.Exception.Message -ne 'Refusing to change an ambiguous or unowned firewall rule.') { throw }
            $blocked = $true
        }
        $remaining = @(Get-TestRule)
        if (-not $blocked -or $remaining.Count -ne 1 -or $remaining[0].Grouping -ne $foreign.Grouping) {
            throw 'Helper did not preserve the unowned same-name rule.'
        }
    }
    Write-Host 'Firewall smoke passed: Private inbound TCP, repeatable install, safe removal and preserved foreign rule.'
} finally {
    # All rules of this unique name were created by this test, not by setup.
    if (Get-TestRule) { $rules.Remove($name) }
}
