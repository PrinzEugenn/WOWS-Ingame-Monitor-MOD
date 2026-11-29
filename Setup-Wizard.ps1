param(
    [switch]$Uninstall
)

$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot

function Find-WowsGameDirs {
    $candidates = New-Object System.Collections.Generic.List[string]

    # 1. Steam libraryfolders.vdf
    $steamRoots = @()
    foreach ($regPath in @(
        'HKCU:\Software\Valve\Steam',
        'HKLM:\SOFTWARE\WOW6432Node\Valve\Steam',
        'HKLM:\SOFTWARE\Valve\Steam'
    )) {
        try {
            $val = (Get-ItemProperty -Path $regPath -ErrorAction SilentlyContinue).SteamPath
            if (-not $val) { $val = (Get-ItemProperty -Path $regPath -ErrorAction SilentlyContinue).InstallPath }
            if ($val -and (Test-Path -LiteralPath $val -PathType Container)) {
                $steamRoots += $val
            }
        } catch {}
    }

    foreach ($steamRoot in ($steamRoots | Select-Object -Unique)) {
        $libPaths = New-Object System.Collections.Generic.List[string]
        $libPaths.Add($steamRoot)
        $vdf = Join-Path $steamRoot 'steamapps\libraryfolders.vdf'
        if (Test-Path -LiteralPath $vdf -PathType Leaf) {
            try {
                $content = Get-Content -LiteralPath $vdf -Raw -Encoding UTF8
                foreach ($m in [regex]::Matches($content, '"path"\s+"([^"]+)"')) {
                    $p = $m.Groups[1].Value -replace '\\\\', '\'
                    if ($p -and (Test-Path -LiteralPath $p -PathType Container) -and (-not $libPaths.Contains($p))) {
                        $libPaths.Add($p)
                    }
                }
            } catch {}
        }
        foreach ($lib in $libPaths) {
            $wows = Join-Path $lib 'steamapps\common\World of Warships'
            if ((Test-Path -LiteralPath (Join-Path $wows 'bin') -PathType Container) -and (-not $candidates.Contains($wows))) {
                $candidates.Add($wows)
            }
        }
    }

    # 2. Common Steam / WGC fallback locations
    foreach ($fallback in @(
        'C:\Program Files (x86)\Steam\steamapps\common\World of Warships',
        'C:\Games\World_of_Warships',
        'D:\Games\World_of_Warships'
    )) {
        if (Test-Path -LiteralPath (Join-Path $fallback 'bin') -PathType Container) {
            $norm = (Resolve-Path -LiteralPath $fallback).Path
            if (-not $candidates.Contains($norm)) { $candidates.Add($norm) }
        }
    }

    return ,$candidates
}

function Resolve-GameDir([bool]$AllowSkip) {
    $candidates = Find-WowsGameDirs
    if ($candidates.Count -eq 1) {
        Write-Host ("Detected game folder: {0}" -f $candidates[0]) -ForegroundColor Green
        $confirm = Read-Host 'Press Enter to use this path, or paste another game folder path'
        if ([string]::IsNullOrWhiteSpace($confirm)) {
            return $candidates[0]
        }
        return $confirm.Trim().Trim('"')
    }
    if ($candidates.Count -gt 1) {
        Write-Host 'Detected multiple World of Warships installations:' -ForegroundColor Yellow
        for ($i = 0; $i -lt $candidates.Count; $i++) {
            Write-Host ("  [{0}] {1}" -f ($i + 1), $candidates[$i])
        }
        $pick = Read-Host 'Enter number (default 1) or paste a custom path'
        if ([string]::IsNullOrWhiteSpace($pick)) { return $candidates[0] }
        $idx = 0
        if ([int]::TryParse($pick.Trim(), [ref]$idx) -and $idx -ge 1 -and $idx -le $candidates.Count) {
            return $candidates[$idx - 1]
        }
        return $pick.Trim().Trim('"')
    }

    if ($AllowSkip) {
        $manual = Read-Host 'Could not auto-detect game folder. Paste path (or press Enter to skip HUD cleanup)'
        return $manual.Trim().Trim('"')
    }
    $manual = Read-Host 'Could not auto-detect game folder. Paste your World of Warships folder path'
    if ([string]::IsNullOrWhiteSpace($manual)) {
        throw 'Game folder path is required.'
    }
    return $manual.Trim().Trim('"')
}

function Find-NumericBuilds([string]$gameDir) {
    $binDir = Join-Path $gameDir 'bin'
    if (-not (Test-Path -LiteralPath $binDir -PathType Container)) {
        return @()
    }
    return @(Get-ChildItem -LiteralPath $binDir -Directory |
        Where-Object { $_.Name -match '^\d+$' } |
        Sort-Object { [int64]$_.Name } -Descending |
        ForEach-Object { $_.Name })
}

function Test-PythonReady {
    $pyCmd = Get-Command python -ErrorAction SilentlyContinue
    if (-not $pyCmd) { return $false }
    try {
        $verOut = & $pyCmd.Source -c "import sys; print(f'{sys.version_info[0]}.{sys.version_info[1]}')" 2>$null
        if ($LASTEXITCODE -ne 0 -or -not $verOut) { return $false }
        $parts = $verOut.Trim().Split('.')
        if ([int]$parts[0] -lt 3 -or ([int]$parts[0] -eq 3 -and [int]$parts[1] -lt 10)) { return $false }
    } catch { return $false }

    $pyDir = Split-Path -Parent $pyCmd.Source
    $pyw = Join-Path $pyDir 'pythonw.exe'
    if (-not (Test-Path -LiteralPath $pyw -PathType Leaf)) {
        $pywCmd = Get-Command pythonw -ErrorAction SilentlyContinue
        if (-not $pywCmd) { return $false }
    }
    return $true
}

function Get-SavedRegion {
    try {
        $runVal = (Get-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run' -Name 'DownBadBattleStatsCompanion' -ErrorAction SilentlyContinue).DownBadBattleStatsCompanion
        if ($runVal -and ($runVal -match '--region\s+(asia|eu|na)')) {
            return $Matches[1].ToLowerInvariant()
        }
    } catch {}
    return 'asia'
}

function Wait-UntilGameClosed {
    while (Get-Process -Name 'WorldOfWarships*' -ErrorAction SilentlyContinue) {
        Write-Host '[Notice] World of Warships is currently running. Please close the game first.' -ForegroundColor Yellow
        $ans = Read-Host 'Close the game then press Enter to re-check (or type "force" to continue anyway)'
        if ($ans -and $ans.Trim().ToLowerInvariant() -eq 'force') { break }
    }
}

Write-Host '============================================================' -ForegroundColor Cyan
if ($Uninstall) {
    Write-Host '  WOWS Ingame Monitor MOD - Quick Uninstaller' -ForegroundColor Cyan
} else {
    Write-Host '  WOWS Ingame Monitor MOD - Quick Installer (v0.4.9)' -ForegroundColor Cyan
}
Write-Host '============================================================' -ForegroundColor Cyan
Write-Host ''

Wait-UntilGameClosed

if ($Uninstall) {
    $errors = @()

    Write-Host '[1/2] Removing background auto-start daemon...' -ForegroundColor Cyan
    try {
        & (Join-Path $root 'Install-AutoStart.ps1') -Uninstall
    } catch {
        $errors += ("Auto-start cleanup failed: {0}" -f $_.Exception.Message)
        Write-Host ("[Warn] {0}" -f $errors[-1]) -ForegroundColor Yellow
    }

    Write-Host '[2/2] Removing in-game mod files...' -ForegroundColor Cyan
    $gameDir = Resolve-GameDir $true
    if ($gameDir -and (Test-Path -LiteralPath $gameDir -PathType Container)) {
        $builds = Find-NumericBuilds $gameDir
        $targetBuilds = @()
        foreach ($b in $builds) {
            $modMarker = Join-Path $gameDir ("bin\{0}\res_mods\PnFMods\DownBadBattleStats" -f $b)
            $xmlMarker = Join-Path $gameDir ("bin\{0}\res_mods\ForgeBlueprints\DownBadBattleStats.xml" -f $b)
            if ((Test-Path -LiteralPath $modMarker) -or (Test-Path -LiteralPath $xmlMarker)) {
                $targetBuilds += $b
            }
        }
        if ($targetBuilds.Count -eq 0 -and $builds.Count -gt 0) {
            $targetBuilds = @($builds[0])
        }
        foreach ($b in $targetBuilds) {
            try {
                & (Join-Path $root 'Install-Mod.ps1') -GameDir $gameDir -Build $b -Uninstall
            } catch {
                $errors += ("HUD cleanup failed for build {0}: {1}" -f $b, $_.Exception.Message)
                Write-Host ("[Warn] {0}" -f $errors[-1]) -ForegroundColor Yellow
            }
        }
    } elseif ($gameDir) {
        $errors += ("Game directory not found: {0}" -f $gameDir)
        Write-Host ("[Warn] {0}" -f $errors[-1]) -ForegroundColor Yellow
    }

    Write-Host ''
    if ($errors.Count -gt 0) {
        Write-Host 'Uninstall finished with warnings:' -ForegroundColor Yellow
        foreach ($e in $errors) { Write-Host ("  - {0}" -f $e) -ForegroundColor Yellow }
        exit 1
    }
    Write-Host 'Uninstall complete.' -ForegroundColor Green
    exit 0
}

# Pre-flight checks BEFORE touching any existing installation
if (-not (Test-PythonReady)) {
    Write-Host '[Error] Python 3.10+ (with pythonw.exe) was not found in PATH.' -ForegroundColor Red
    Write-Host 'Install Python 3.10+ from https://www.python.org/downloads/ (check "Add python.exe to PATH") and re-run.' -ForegroundColor Yellow
    exit 1
}

$gameDir = Resolve-GameDir $false
if (-not (Test-Path -LiteralPath $gameDir -PathType Container)) {
    throw "Game directory does not exist: $gameDir"
}
$builds = Find-NumericBuilds $gameDir
if ($builds.Count -eq 0) {
    throw "No numeric build folders found under: $(Join-Path $gameDir 'bin')"
}
$build = $builds[0]
Write-Host ("Using build: {0}" -f $build) -ForegroundColor Green
Write-Host ''

# Check ModForge & TTaroModUtils
$resMods = Join-Path $gameDir ("bin\{0}\res_mods" -f $build)
$missingDeps = @()
if (-not (Test-Path -LiteralPath (Join-Path $resMods 'PnFMods\ModForge\Main.py') -PathType Leaf)) {
    $missingDeps += 'ModForge (https://github.com/AndrewTaro/ModForge)'
}
if (-not (Test-Path -LiteralPath (Join-Path $resMods 'PnFMods\TTaroModUtils\Main.py') -PathType Leaf)) {
    $missingDeps += 'TTaroModUtils (https://github.com/AndrewTaro/TTaroModUtils)'
}
if ($missingDeps.Count -gt 0) {
    Write-Host '[Error] Missing required in-game dependencies in res_mods:' -ForegroundColor Red
    foreach ($dep in $missingDeps) {
        Write-Host ("  - {0}" -f $dep) -ForegroundColor Yellow
    }
    Write-Host 'Install both dependencies first (e.g. via GitHub or Aslain ModPack), then re-run this installer.' -ForegroundColor Yellow
    exit 1
}

# Check / save WG Application ID (masked input so it does not echo plaintext)
$appIdFile = Join-Path $root 'application-id.local'
$hasAppId = ($env:WOWS_APPLICATION_ID -and $env:WOWS_APPLICATION_ID.Trim().Length -gt 0) -or
            ((Test-Path -LiteralPath $appIdFile -PathType Leaf) -and ((Get-Content -LiteralPath $appIdFile -Raw -Encoding UTF8).Trim().Length -gt 0))

if (-not $hasAppId) {
    Write-Host 'Wargaming Public API Application ID (free at https://developers.wargaming.net/)' -ForegroundColor Cyan
    $sec = Read-Host 'Paste your Application ID (input hidden; press Enter to skip for offline roster mode)' -AsSecureString
    $bstr = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
    try {
        $inputId = [System.Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr)
    } finally {
        if ($bstr -ne [IntPtr]::Zero) { [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
    }
    if (-not [string]::IsNullOrWhiteSpace($inputId)) {
        [System.IO.File]::WriteAllText($appIdFile, $inputId.Trim(), (New-Object System.Text.UTF8Encoding($false)))
        Write-Host 'Saved locally to application-id.local (sent only to Wargaming API when querying stats).' -ForegroundColor Green
    } else {
        Write-Host 'Skipped Application ID. You can save it into application-id.local later.' -ForegroundColor Yellow
    }
    Write-Host ''
}

# Pick server region (preserve existing configured region as default)
$defaultRegion = Get-SavedRegion
$regionInput = Read-Host ("Select your server region [asia / eu / na] (default: {0})" -f $defaultRegion)
$region = if ([string]::IsNullOrWhiteSpace($regionInput)) { $defaultRegion } else { $regionInput.Trim().ToLowerInvariant() }
if ($region -notin @('asia', 'eu', 'na')) {
    Write-Host ("Invalid region '{0}', falling back to '{1}'." -f $region, $defaultRegion) -ForegroundColor Yellow
    $region = $defaultRegion
}

Write-Host ''
Write-Host '[1/2] Installing in-game HUD mod...' -ForegroundColor Cyan
& (Join-Path $root 'Install-Mod.ps1') -GameDir $gameDir -Build $build -Uninstall | Out-Null
& (Join-Path $root 'Install-Mod.ps1') -GameDir $gameDir -Build $build

Write-Host '[2/2] Enabling silent background companion (starts automatically with WoWS)...' -ForegroundColor Cyan
& (Join-Path $root 'Install-AutoStart.ps1') -Region $region

Write-Host ''
Write-Host '============================================================' -ForegroundColor Green
Write-Host '  Setup Complete!' -ForegroundColor Green
Write-Host '  Launch World of Warships and hold Middle Mouse in battle.' -ForegroundColor Green
Write-Host '============================================================' -ForegroundColor Green
