param(
    [string]$GameDir,
    [string]$Build,
    [ValidateSet('asia', 'eu', 'na')][string]$Region = 'asia',
    [string]$Replay
)

$ErrorActionPreference = 'Stop'

function Resolve-WowsGameDir {
    param([string]$ExplicitDir)
    if ($ExplicitDir) {
        return (Resolve-Path -LiteralPath $ExplicitDir).Path
    }
    if ($env:WOWS_GAME_DIR -and (Test-Path -LiteralPath $env:WOWS_GAME_DIR -PathType Container)) {
        return (Resolve-Path -LiteralPath $env:WOWS_GAME_DIR).Path
    }

    $candidates = New-Object System.Collections.Generic.List[string]

    # 1. Discover Steam libraries via registry & libraryfolders.vdf
    $steamRoots = New-Object System.Collections.Generic.List[string]
    foreach ($regPath in @('HKCU:\Software\Valve\Steam', 'HKLM:\SOFTWARE\WOW6432Node\Valve\Steam', 'HKLM:\SOFTWARE\Valve\Steam')) {
        try {
            $props = Get-ItemProperty -Path $regPath -ErrorAction SilentlyContinue
            if ($props) {
                foreach ($propName in @('SteamPath', 'InstallPath')) {
                    $val = $props.$propName
                    if ($val -and (Test-Path -LiteralPath $val -PathType Container)) {
                        $norm = (Resolve-Path -LiteralPath $val).Path
                        if (-not $steamRoots.Contains($norm)) { $steamRoots.Add($norm) }
                    }
                }
            }
        } catch {}
    }

    foreach ($steamRoot in $steamRoots) {
        $libPaths = New-Object System.Collections.Generic.List[string]
        $libPaths.Add($steamRoot)
        $vdfPath = Join-Path $steamRoot 'steamapps\libraryfolders.vdf'
        if (Test-Path -LiteralPath $vdfPath -PathType Leaf) {
            try {
                $content = Get-Content -LiteralPath $vdfPath -Raw -ErrorAction SilentlyContinue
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

    # 2. Common fallback locations (Steam & WGC)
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

    if ($candidates.Count -eq 1) {
        return $candidates[0]
    }
    if ($candidates.Count -gt 1) {
        Write-Host 'Detected multiple World of Warships installations:' -ForegroundColor Yellow
        for ($i = 0; $i -lt $candidates.Count; $i++) {
            Write-Host ("  [{0}] {1}" -f ($i + 1), $candidates[$i])
        }
        throw 'Multiple installations found. Please pass -GameDir "<path>" explicitly.'
    }
    throw 'Could not auto-detect World of Warships directory. Please pass -GameDir "<path>".'
}

function Resolve-WowsBuild {
    param([string]$GameRoot, [string]$ExplicitBuild)
    if ($ExplicitBuild) {
        if ($ExplicitBuild -notmatch '^\d+$') { throw 'Build must be a numeric game build.' }
        return $ExplicitBuild
    }
    $binDir = Join-Path $GameRoot 'bin'
    if (-not (Test-Path -LiteralPath $binDir -PathType Container)) {
        throw "No 'bin' directory found under $GameRoot."
    }
    $builds = Get-ChildItem -LiteralPath $binDir -Directory |
        Where-Object { $_.Name -match '^\d+$' } |
        Sort-Object { [int64]$_.Name } -Descending
    if (-not $builds -or $builds.Count -eq 0) {
        throw "No numeric game build directory found under $binDir."
    }
    return $builds[0].Name
}

$game = Resolve-WowsGameDir -ExplicitDir $GameDir
$resolvedBuild = Resolve-WowsBuild -GameRoot $game -ExplicitBuild $Build
$mod = Join-Path $game "bin/$resolvedBuild/res_mods/PnFMods/DownBadBattleStats"
if (-not (Test-Path -LiteralPath (Join-Path $mod 'Main.py') -PathType Leaf)) {
    throw "DownBadBattleStats is not installed in latest build '$resolvedBuild' ($game). Please run Install-Mod.ps1 -GameDir `"$game`" -Build `"$resolvedBuild`" first."
}

Write-Host "[DownBadBattleStats] GameDir : $game" -ForegroundColor Cyan
Write-Host "[DownBadBattleStats] Build   : $resolvedBuild (Region: $Region)" -ForegroundColor Cyan

$output = Join-Path $mod 'downbad-battle-stats.xml'
# battle_stats.py arbitrates live watchers before either can write the snapshot.
$query = @()
if ($env:WOWS_APPLICATION_ID -or (Test-Path -LiteralPath (Join-Path $PSScriptRoot 'application-id.local'))) {
    $query = @('--query')
} else {
    Write-Warning 'No Wargaming application ID found. Running in roster-only mode.'
}
$source = Join-Path $game 'replays'
$mode = @('--watch', '--game-log', (Join-Path $game 'profile/python.log'))
if ($Replay) {
    $source = (Resolve-Path -LiteralPath $Replay).Path
    $mode = @()
} else {
    Write-Host '[DownBadBattleStats] Watching live battles... Keep this window open while playing (Ctrl+C to stop).' -ForegroundColor Green
}
python (Join-Path $PSScriptRoot 'battle_stats.py') $source --output $output --region $Region @mode @query
exit $LASTEXITCODE
