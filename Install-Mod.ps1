param(
    [Parameter(Mandatory)][string]$GameDir,
    [Parameter(Mandatory)][string]$Build,
    [switch]$Uninstall
)

$ErrorActionPreference = 'Stop'
$game = (Resolve-Path -LiteralPath $GameDir).Path
if ($Build -notmatch '^\d+$') { throw 'Build must be a numeric game build.' }
$target = Join-Path $game "bin/$Build/res_mods"
$source = Join-Path $PSScriptRoot 'client/res_mods'
$files = @(
    'ForgeBlueprints/DownBadBattleStats.xml'
    'ModSchemas/downbad-battle-stats.schema.json'
    'gui/unbound2/PnFMods/DownBadBattleStats.unbound'
    'PnFMods/DownBadBattleStats/Main.py'
)

if ($Uninstall) {
    $removed = @()
    foreach ($file in ($files + @('PnFMods/DownBadBattleStats/downbad-battle-stats.xml', 'PnFMods/DownBadBattleStats/downbad-battle-stats.xml.tmp'))) {
        $destination = Join-Path $target $file
        if (Test-Path -LiteralPath $destination -PathType Leaf) {
            Remove-Item -LiteralPath $destination -Force
            $removed += $file
        }
    }
    $modDir = Join-Path $target 'PnFMods/DownBadBattleStats'
    if ((Test-Path -LiteralPath $modDir -PathType Container) -and -not (Get-ChildItem -LiteralPath $modDir -Force)) {
        Remove-Item -LiteralPath $modDir -Force
    }
    $menuPath = Join-Path $target 'gui/unbound2/pc/context_menu/context_menu_player.unbound'
    if (Test-Path -LiteralPath $menuPath -PathType Leaf) {
        $content = Get-Content -LiteralPath $menuPath -Raw -Encoding UTF8
        if ($content -match 'DBBS_ContextStats') {
            Remove-Item -LiteralPath $menuPath -Force
            $removed += 'gui/unbound2/pc/context_menu/context_menu_player.unbound'
        }
    }
    $battleElements = Join-Path $target 'gui/battle_elements.xml'
    if (Test-Path -LiteralPath $battleElements -PathType Leaf) {
        [xml]$doc = Get-Content -LiteralPath $battleElements -Raw -Encoding UTF8
        $nodes = $doc.SelectNodes("//element[@name='unbound2DownBadBattleStats']")
        if ($nodes.Count -gt 0) {
            foreach ($node in $nodes) {
                $null = $node.ParentNode.RemoveChild($node)
            }
            $doc.Save($battleElements)
            $removed += 'gui/battle_elements.xml (DBBS_Hud entry)'
        }
    }
    Write-Output "Uninstalled DownBadBattleStats from $target ($($removed.Count) item(s) removed)"
    exit 0
}

$required = @(
    'PnFMods/ModForge/Main.py'
    'PnFMods/TTaroModUtils/Main.py'
)
foreach ($file in $required) {
    if (-not (Test-Path -LiteralPath (Join-Path $target $file) -PathType Leaf)) {
        throw "Missing dependency: $file"
    }
}

foreach ($file in $files) {
    $original = Join-Path $source $file
    $destination = Join-Path $target $file
    if (Test-Path -LiteralPath $destination) {
        if ((Get-FileHash -LiteralPath $original).Hash -ne (Get-FileHash -LiteralPath $destination).Hash) {
            throw "Already exists with different content: $destination"
        }
    }
}
foreach ($file in $files) {
    $destination = Join-Path $target $file
    if (-not (Test-Path -LiteralPath $destination)) {
        New-Item -ItemType Directory -Path (Split-Path -Parent $destination) -Force | Out-Null
        Copy-Item -LiteralPath (Join-Path $source $file) -Destination $destination
    }
}
Write-Output "Installed DownBadBattleStats in $target"
