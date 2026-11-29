[CmdletBinding(DefaultParameterSetName = 'Install')]
param(
    [Parameter(Mandatory, ParameterSetName = 'Uninstall')][switch]$Uninstall,
    [Parameter(Mandatory, ParameterSetName = 'Status')][switch]$Status,
    [Parameter(ParameterSetName = 'Install')]
    [ValidateSet('asia', 'eu', 'na')][string]$Region = 'asia'
)

$ErrorActionPreference = 'Stop'
$runKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$runName = 'DownBadBattleStatsCompanion'
$legacyRunName = 'DownBadBattleStatsAutoSync'
$daemon = Join-Path $PSScriptRoot 'companion_daemon.py'
$watcher = Join-Path $PSScriptRoot 'battle_stats.py'
$sessionId = (Get-Process -Id $PID).SessionId

function Get-ScriptInvocation {
    param([string]$CommandLine, [string]$ScriptPath)

    $path = [regex]::Escape($ScriptPath)
    $pattern = '^(?:"[^"]+"|\S+)\s+(?:-B\s+)?(?:"' + $path + '"|' + $path + ')(?=\s|$)(.*)$'
    $match = [regex]::Match($CommandLine, $pattern, 'IgnoreCase')
    if ($match.Success) {
        $arguments = foreach ($token in [regex]::Matches($match.Groups[1].Value, '"[^"]*"|[^\s"]+')) {
            $token.Value.Trim('"')
        }
        [PSCustomObject]@{ Arguments = $arguments }
    }
}

function Get-CompanionProcesses {
    $filter = "SessionId = $sessionId AND (Name = 'python.exe' OR Name = 'pythonw.exe')"
    foreach ($entry in Get-CimInstance Win32_Process -Filter $filter) {
        if (-not $entry.CommandLine) { continue }
        $invocation = Get-ScriptInvocation $entry.CommandLine $daemon
        if ($invocation) {
            if ($invocation.Arguments -notcontains '--stop' -and $invocation.Arguments -notcontains '--once') {
                [PSCustomObject]@{ Role = 'Daemon'; Entry = $entry }
            }
        } elseif ((Get-ScriptInvocation $entry.CommandLine $watcher).Arguments -contains '--watch') {
            [PSCustomObject]@{ Role = 'Watcher'; Entry = $entry }
        }
    }
}

function Open-OriginalProcess {
    param($Entry)

    $process = Get-Process -Id $Entry.ProcessId -ErrorAction SilentlyContinue
    if ($process) {
        try {
            # Cache the process handle before checking creation time to guard against PID reuse.
            $null = $process.Handle
            if ([Math]::Abs(($process.StartTime - $Entry.CreationDate).TotalMilliseconds) -lt 2) {
                return $process
            }
        } catch [InvalidOperationException], [System.ComponentModel.Win32Exception] {
            if (-not $process.HasExited) { throw }
        }
        $process.Dispose()
    }
}

function Stop-ExactProcess {
    param($Entry)

    $process = Open-OriginalProcess $Entry
    if ($process) {
        try {
            if (-not $process.HasExited) {
                try { $process.Kill() } catch [InvalidOperationException] {
                    if (-not $process.HasExited) { throw }
                }
                if (-not $process.WaitForExit(10000)) {
                    throw 'Timed out stopping a DownBadBattleStats process.'
                }
            }
        } finally {
            $process.Dispose()
        }
    }
}

function Start-HiddenPython {
    param([string]$Executable, [string]$Arguments)

    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = $Executable
    $info.Arguments = $Arguments
    $info.WorkingDirectory = $PSScriptRoot
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    [System.Diagnostics.Process]::Start($info)
}

function Stop-CompanionDaemon {
    param($Entries)

    $active = @($Entries | Where-Object Role -eq 'Daemon')
    if ($active.Count -eq 0) { return }
    $first = $active[0].Entry
    if (-not $first.ExecutablePath) { throw 'Could not resolve the running daemon interpreter.' }

    $signal = Start-HiddenPython $first.ExecutablePath ('-B "' + $daemon + '" --stop')
    try {
        if (-not $signal.WaitForExit(15000)) {
            throw 'Timed out requesting daemon shutdown.'
        }
        $exitCode = $signal.ExitCode
    } finally {
        $signal.Dispose()
    }
    if ($exitCode -eq 2) {
        # The previous daemon had no stop endpoint. Its Windows job reaps its watcher.
        foreach ($item in $active) { Stop-ExactProcess $item.Entry }
        return
    }
    if ($exitCode -ne 0) { throw 'Could not request daemon shutdown.' }
    foreach ($item in $active) {
        $process = Open-OriginalProcess $item.Entry
        if ($process) {
            try {
                if (-not $process.WaitForExit(10000)) {
                    throw 'Timed out waiting for the daemon to exit.'
                }
            } finally {
                $process.Dispose()
            }
        }
    }
}

function Remove-LegacyRegistration {
    $legacy = Get-ItemProperty -LiteralPath $runKey -Name $legacyRunName -ErrorAction SilentlyContinue
    if ($legacy -and $legacy.$legacyRunName -match ('(?:"{0}"|\s{0})(?=\s|$)' -f [regex]::Escape($daemon))) {
        Remove-ItemProperty -LiteralPath $runKey -Name $legacyRunName
    }
}

if ($Status) {
    $registered = $null -ne (Get-ItemProperty -LiteralPath $runKey -Name $runName -ErrorAction SilentlyContinue)
    $processes = @(Get-CompanionProcesses)
    $daemons = @($processes | Where-Object Role -eq 'Daemon')
    $watchers = @($processes | Where-Object Role -eq 'Watcher')
    Write-Output "Startup registered: $registered"
    if ($daemons.Count) {
        Write-Output ('Daemon PID: ' + ($daemons.Entry.ProcessId -join ', '))
    } else {
        Write-Output 'Daemon: stopped'
    }
    if ($watchers.Count) {
        foreach ($item in $watchers) {
            $owner = 'manual'
            if ($daemons.Entry.ProcessId -contains $item.Entry.ParentProcessId) { $owner = 'daemon' }
            Write-Output ('Watcher: running (PID {0}, {1})' -f $item.Entry.ProcessId, $owner)
        }
    } else {
        Write-Output 'Watcher: stopped'
    }
    return
}

if ($Uninstall) {
    if (Get-ItemProperty -LiteralPath $runKey -Name $runName -ErrorAction SilentlyContinue) {
        Remove-ItemProperty -LiteralPath $runKey -Name $runName
    }
    Remove-LegacyRegistration
    Stop-CompanionDaemon @(Get-CompanionProcesses)
    Write-Output 'DownBadBattleStats startup removed and daemon stopped.'
    return
}

foreach ($script in @($daemon, $watcher)) {
    if (-not (Test-Path -LiteralPath $script -PathType Leaf)) { throw 'A companion script is missing.' }
}

$pythonw = $null
$python = Get-Command python.exe -CommandType Application -ErrorAction SilentlyContinue |
    Select-Object -First 1
if ($python) {
    $sibling = Join-Path (Split-Path -Parent $python.Source) 'pythonw.exe'
    if (Test-Path -LiteralPath $sibling -PathType Leaf) { $pythonw = $sibling }
}
if (-not $pythonw) {
    $pythonw = (Get-Command pythonw.exe -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1).Source
}
if (-not $pythonw) { throw 'Python 3 with pythonw.exe is required.' }

Stop-CompanionDaemon @(Get-CompanionProcesses)
foreach ($item in Get-CompanionProcesses) {
    if ($item.Role -eq 'Watcher') { Stop-ExactProcess $item.Entry }
}

$arguments = '"' + $daemon + '" --region ' + $Region.ToLowerInvariant()
$command = '"' + $pythonw + '" ' + $arguments
if (-not (Test-Path -LiteralPath $runKey)) {
    New-Item -Path $runKey -Force | Out-Null
}
New-ItemProperty -LiteralPath $runKey -Name $runName -PropertyType String -Value $command -Force | Out-Null
Remove-LegacyRegistration

$started = Start-HiddenPython $pythonw $arguments
try {
    if ($started.WaitForExit(1000)) {
        throw 'The new daemon exited during startup. Check companion-daemon.log.'
    }
    Write-Output ('DownBadBattleStats startup registered. Daemon PID: ' + $started.Id)
} finally {
    $started.Dispose()
}
