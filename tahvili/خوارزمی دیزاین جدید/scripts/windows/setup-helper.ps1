# Installer helper. All operations act only on the selected data and app roots.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][ValidateSet('Prepare','Finalize','Uninstall')][string]$Action,
    [Parameter(Mandatory=$true)][string]$DataDir,
    [Parameter(Mandatory=$true)][string]$AppDir,
    [Parameter(Mandatory=$true)][ValidateSet('true','false')][string]$Update,
    [ValidateRange(1,65535)][int]$Port = 8000,
    [switch]$ResumeConfig,
    [switch]$DeleteData
)
$ErrorActionPreference = 'Stop'
$data = [IO.Path]::GetFullPath($DataDir).TrimEnd('\')
$app = [IO.Path]::GetFullPath($AppDir).TrimEnd('\')
$db = Join-Path $data 'gaj_db.db'
$config = Join-Path $data '.env'
$serviceName = 'KharazmiServer'
$server = Join-Path $app 'KharazmiServer\KharazmiServer.exe'
$wrapper = Join-Path $app 'KharazmiService.exe'
$phase = 'initial'
$serviceErrorCode = 0

function Register-ServerService([string]$binaryPath) {
    # Use the Unicode service API directly: PowerShell 5.1's native command
    # argument serialization can strip embedded quotes from paths with spaces.
    Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
namespace Kharazmi {
    public static class NativeService {
        [DllImport("advapi32.dll", EntryPoint="OpenSCManagerW", CharSet=CharSet.Unicode, SetLastError=true)]
        private static extern IntPtr OpenSCManager(string machine, string database, uint access);
        [DllImport("advapi32.dll", EntryPoint="CreateServiceW", CharSet=CharSet.Unicode, SetLastError=true)]
        private static extern IntPtr CreateService(IntPtr manager, string name, string display, uint access,
            uint type, uint start, uint control, string binary, string group, IntPtr tag,
            string dependencies, string account, string password);
        [DllImport("advapi32.dll", SetLastError=true)]
        private static extern bool CloseServiceHandle(IntPtr handle);
        public static int Create(string binary) {
            IntPtr manager = OpenSCManager(null, null, 0x0002);
            if (manager == IntPtr.Zero) return Marshal.GetLastWin32Error();
            try {
                IntPtr service = CreateService(manager, "KharazmiServer", "KharazmiServer", 0x0004,
                    0x10, 0x02, 0x01, binary, null, IntPtr.Zero, null, null, null);
                if (service == IntPtr.Zero) return Marshal.GetLastWin32Error();
                CloseServiceHandle(service);
                return 0;
            } finally { CloseServiceHandle(manager); }
        }
    }
}
'@
    return [Kharazmi.NativeService]::Create($binaryPath)
}
function Stop-Server {
    $svc = Get-Service -Name $serviceName -ErrorAction Stop
    if ($svc.Status -ne [ServiceProcess.ServiceControllerStatus]::Stopped) {
        Stop-Service -Name $serviceName -ErrorAction Stop
        $svc.WaitForStatus([ServiceProcess.ServiceControllerStatus]::Stopped, [TimeSpan]::FromSeconds(60))
    }
    if (Test-Path -LiteralPath $db -PathType Leaf) {
        # Do not proceed while another writer or the service still holds the DB.
        $handle = [IO.File]::Open($db, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::None)
        $handle.Dispose()
    }
}
function Assert-SafeDataRoot {
    if ([string]::IsNullOrWhiteSpace($data) -or $data -eq [IO.Path]::GetPathRoot($data).TrimEnd('\')) {
        throw 'Unsafe data directory.'
    }
    if ((Get-Item -LiteralPath $data -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) {
        throw 'Data directory may not be a reparse point.'
    }
}
function Check-PrivateAcl([string]$path) {
    $script:phase = 'resume-acl-stat'
    $item = Get-Item -LiteralPath $path -Force -ErrorAction Stop
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Reparse point is not allowed.' }
    $script:phase = 'resume-acl-read'
    $acl = $item.GetAccessControl()
    foreach ($entry in $acl.Access) {
        if ($entry.AccessControlType -eq [Security.AccessControl.AccessControlType]::Allow) {
            $script:phase = 'resume-acl-translate'
            $sid = $entry.IdentityReference.Translate([Security.Principal.SecurityIdentifier]).Value
            $script:phase = 'resume-acl-rejected-identity'
            if ($sid -notin @('S-1-5-18', 'S-1-5-32-544')) { throw 'Unsafe existing configuration permissions.' }
        }
    }
}
function Validate-ResumeConfig {
    $script:phase = 'resume-data-acl'
    Check-PrivateAcl $data
    $script:phase = 'resume-config-acl'
    Check-PrivateAcl $config
    $script:phase = 'resume-config-validation'
    $lines = @(Get-Content -LiteralPath $config -ErrorAction Stop)
    $expected = 'DATABASE_URL=sqlite:///' + $db.Replace('\','/')
    $script:phase = 'resume-config-env'
    if (@($lines | Where-Object { $_ -ceq 'ENV=production' }).Count -ne 1) { throw 'Invalid environment.' }
    $script:phase = 'resume-config-database-path'
    if (@($lines | Where-Object { $_ -ieq $expected }).Count -ne 1) { throw 'Invalid database path.' }
    $script:phase = 'resume-config-secret-present'
    if (@($lines | Where-Object { $_ -match '^JWT_SECRET_KEY=.+$' }).Count -ne 1) { throw 'Invalid secret.' }
    $script:phase = 'resume-config-database-count'
    if (@($lines | Where-Object { $_ -match '^DATABASE_URL=' }).Count -ne 1) { throw 'Invalid database configuration.' }
    $script:phase = 'resume-config-env-count'
    if (@($lines | Where-Object { $_ -match '^ENV=' }).Count -ne 1) { throw 'Invalid environment configuration.' }
    $script:phase = 'resume-port-validation'
    Read-Port | Out-Null
}
function Read-Port {
    $portLines = @(Get-Content -LiteralPath $config | Where-Object { $_ -match '^PORT=([0-9]{1,5})$' })
    if ($portLines.Count -ne 1) { throw 'Invalid server port configuration.' }
    $value = [int]$portLines[0].Substring(5)
    if ($value -lt 1 -or $value -gt 65535) { throw 'Invalid server port.' }
    return $value
}
function Wait-Health([int]$serverPort) {
    # GetExtendedTcpTable is loaded only in Finalize, after files are installed.
    . (Join-Path $PSScriptRoot 'tcp-owners.ps1')
    $deadline = [DateTime]::UtcNow.AddSeconds(180)
    while ([DateTime]::UtcNow -lt $deadline) {
        try {
            $svc = Get-Service -Name $serviceName -ErrorAction Stop
            if ($svc.Status -eq [ServiceProcess.ServiceControllerStatus]::Running) {
                $response = Invoke-WebRequest -Uri ("http://127.0.0.1:{0}/_installer/health" -f $serverPort) -UseBasicParsing -TimeoutSec 2
                if ($response.StatusCode -eq 200 -and $response.Content -match '"status"\s*:\s*"ok"') {
                    foreach ($ownerPid in [Kharazmi.TcpOwners]::ListeningOwners($serverPort)) {
                        $owner = Get-Process -Id $ownerPid -ErrorAction SilentlyContinue
                        if ($owner -and $owner.Path -and [IO.Path]::GetFullPath($owner.Path) -ieq [IO.Path]::GetFullPath($server)) { return }
                    }
                }
            }
        } catch { }
        Start-Sleep -Milliseconds 500
    }
    throw 'Server startup or health check failed.'
}
try {
    if ($Action -eq 'Prepare') {
        $phase = 'prepare-check'
        if ($Update -eq 'true') {
            if (-not (Test-Path -LiteralPath $db -PathType Leaf) -or -not (Test-Path -LiteralPath $config -PathType Leaf)) {
                throw 'Update requires an existing database and configuration.'
            }
            Assert-SafeDataRoot
            $phase = 'stop-existing-service'
            Stop-Server
        } else {
            if ($ResumeConfig) {
                if ((Test-Path -LiteralPath $db) -or -not (Test-Path -LiteralPath $config -PathType Leaf) -or
                    (Get-Service -Name $serviceName -ErrorAction SilentlyContinue)) {
                    throw 'Incomplete install cannot be resumed safely.'
                }
                $phase = 'validate-existing-config'
                Validate-ResumeConfig
                exit 0
            }
            if ((Test-Path -LiteralPath $db) -or (Test-Path -LiteralPath $config) -or (Get-Service -Name $serviceName -ErrorAction SilentlyContinue)) {
                throw 'Existing data, configuration or service prevents a fresh installation.'
            }
            $phase = 'create-data-directory'
            [IO.Directory]::CreateDirectory($data) | Out-Null
            Assert-SafeDataRoot
            # Remove inheritance and grant only local SYSTEM and administrators.
            $phase = 'restrict-data-acl'
            # /grant:r only replaces entries for the named SIDs; reset first so
            # a pre-existing explicit grant to another identity cannot survive.
            & icacls.exe $data /reset | Out-Null
            if ($LASTEXITCODE -ne 0) { throw 'Could not reset data directory permissions.' }
            & icacls.exe $data /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' | Out-Null
            if ($LASTEXITCODE -ne 0) { throw 'Could not restrict data directory permissions.' }
            [IO.Directory]::CreateDirectory((Join-Path $data 'logs')) | Out-Null
            $phase = 'generate-configuration'
            $random = New-Object byte[] 32
            $generator = New-Object Security.Cryptography.RNGCryptoServiceProvider
            try { $generator.GetBytes($random) } finally { $generator.Dispose() }
            $token = [BitConverter]::ToString($random).Replace('-','').ToLowerInvariant()
            [Array]::Clear($random, 0, $random.Length)
            $url = 'sqlite:///' + $db.Replace('\','/')
            $contents = "ENV=production`nDATABASE_URL=$url`nJWT_SECRET_KEY=$token`nPORT=$Port`nKHARAZMI_BIND_ADDRESS=0.0.0.0`n"
            # CreateNew fails closed rather than overwriting an existing config.
            $stream = [IO.File]::Open($config, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write, [IO.FileShare]::None)
            try {
                $writer = New-Object IO.StreamWriter($stream, (New-Object Text.UTF8Encoding($false)))
                try { $writer.Write($contents) } finally { $writer.Dispose() }
            } finally { $stream.Dispose(); $token = $null; $contents = $null }
        }
    } elseif ($Action -eq 'Finalize') {
        if (-not (Test-Path -LiteralPath $wrapper -PathType Leaf) -or -not (Test-Path -LiteralPath $server -PathType Leaf)) {
            throw 'Installed server files are missing.'
        }
        $phase = 'read-port'
        $chosenPort = Read-Port
        if ($Update -eq 'false') {
            $serviceCommand = '"' + $wrapper + '" --data-dir "' + $data + '"'
            $phase = 'register-service'
            $serviceErrorCode = Register-ServerService $serviceCommand
            if ($serviceErrorCode -ne 0) { throw 'Could not register server service.' }
        }
        $phase = 'start-service'
        Start-Service -Name $serviceName -ErrorAction Stop
        $phase = 'health-check'
        Wait-Health $chosenPort
        # An interrupted fresh install can already have a DB but no firewall rule.
        $phase = 'private-firewall'
        & (Join-Path $app 'firewall.ps1') -Action Ensure -Port $chosenPort -ProgramPath $server
    } else {
        $svc = Get-Service -Name $serviceName -ErrorAction SilentlyContinue
        if ($svc) {
            Stop-Server
            & sc.exe delete $serviceName | Out-Null
            if ($LASTEXITCODE -ne 0) { throw 'Could not remove server service.' }
        }
        if (Test-Path -LiteralPath $config -PathType Leaf) {
            $chosenPort = Read-Port
            $firewallHelper = Join-Path $app 'firewall.ps1'
            if (Test-Path -LiteralPath $firewallHelper -PathType Leaf) {
                $phase = 'private-firewall-remove'
                & $firewallHelper -Action Remove -Port $chosenPort -ProgramPath $server
            }
        }
        if ($DeleteData -and (Test-Path -LiteralPath $data -PathType Container)) {
            Assert-SafeDataRoot
            if (@(Get-ChildItem -LiteralPath $data -Force -Recurse | Where-Object { $_.Attributes -band [IO.FileAttributes]::ReparsePoint }).Count -ne 0) {
                throw 'Refusing to delete a data directory containing reparse points.'
            }
            Remove-Item -LiteralPath $data -Recurse -Force
        }
    }
    exit 0
} catch {
    # Do not print exception details, configuration values, passwords or URLs.
    $failure = $_.Exception
    try {
        $logDir = Join-Path $data 'logs'
        if (Test-Path -LiteralPath $logDir -PathType Container) {
            $entry = "Failed phase: {0}`n" -f $phase
            if ($phase -eq 'register-service' -and $serviceErrorCode -ne 0) {
                $entry += ('Service registration Windows error: {0}' -f $serviceErrorCode) + "`n"
            }
            if ($phase -in @('private-firewall', 'private-firewall-remove')) {
                while ($failure -and $failure -isnot [Runtime.InteropServices.COMException]) {
                    $failure = $failure.InnerException
                }
                if ($failure) { $entry += ('Firewall Windows error: 0x{0:X8}' -f $failure.HResult) + "`n" }
            }
            [IO.File]::AppendAllText((Join-Path $logDir 'setup-state.log'), $entry)
        }
    } catch { }
    [Console]::Error.WriteLine('Kharazmi setup operation failed. Check the service and backup directory.')
    exit 1
}
