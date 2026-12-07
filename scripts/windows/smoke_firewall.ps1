$ErrorActionPreference = 'Stop'
$name = "KharazmiServer-CI-$PID"
$port = 39199
$program = Join-Path $env:WINDIR 'System32\notepad.exe'
$helper = Join-Path $PSScriptRoot 'firewall.ps1'
if (Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue) {
    throw 'Refusing to modify an existing test rule.'
}
try {
    & $helper -Action Ensure -RuleName $name -Port $port -ProgramPath $program
    $rule = Get-NetFirewallRule -Name $name -ErrorAction Stop
    $portFilter = $rule | Get-NetFirewallPortFilter
    $appFilter = $rule | Get-NetFirewallApplicationFilter
    if ($rule.Profile.ToString() -ne 'Private' -or $rule.Direction.ToString() -ne 'Inbound' -or
        $rule.Action.ToString() -ne 'Allow' -or $rule.DisplayGroup -ne 'KharazmiServer' -or
        $portFilter.Protocol.ToString() -ne 'TCP' -or $portFilter.LocalPort.ToString() -ne "$port" -or
        $appFilter.Program -ine $program) {
        throw 'Firewall rule did not match the required private-only specification.'
    }
    & $helper -Action Remove -RuleName $name -Port $port -ProgramPath $program
    if (Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue) {
        throw 'Owned test firewall rule was not removed.'
    }
    Write-Host 'Firewall smoke passed: Private inbound TCP for the chosen port and program only.'
} finally {
    & $helper -Action Remove -RuleName $name -Port $port -ProgramPath $program
}
