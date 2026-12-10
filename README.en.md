[简体中文](README.md) | **English**

# WOWS Ingame Monitor MOD (`DownBadBattleStats`)

> **Target Game Build**: World of Warships **`15.11.0`** (Build `13699633`) · Mod `v0.5.0`

I made this to check both teams' stats directly inside a match without alt-tabbing or using a second monitor. Hold the **Middle Mouse Button** to open the panel and release it to close — ship controls (WASD) stay unaffected.

![In-Game HUD Screenshot](docs/hud-preview.png)
*▲ Actual in-game screenshot (all player names and clan tags are redacted for privacy).*

---

## What It Shows

- **Team Averages**: Top bar shows both teams' battle-weighted account/ship win rate and weighted average damage.
- **Per-Player Roster**: Matches the native `Tab` scoreboard order with clan tags, account & current-ship WR, battles, and average damage. Your own row is highlighted; sunk ships fade out automatically.
- **Collapsible Summary Panel** (off by default): Compares tier counts across both teams and lists top-tier players by ship class.
- **Flexible Controls & In-Game Settings**: Hold **Middle Mouse** to peek and release to hide, or click the stats icon to pin and press `Esc` to close. Hold `Ctrl` and click the entry/gear icon to configure the hotkey (`` ` ``, `F8`, `F9`, `Home`, or disabled), panel size/scale, frosted glass opacity, and tier colors live in-game.

<p align="center">
  <img src="docs/settings-preview.png" alt="In-Game Settings Panel Screenshot" width="280" />
  <br />
  <em>▲ Actual in-game settings panel (live hotkeys, sizing, frosted-glass opacity, and color presets).</em>
</p>

### Win-Rate Tiers
Based 100% on Random Battles account win rate (minimum 100 battles; hidden profiles and under-100-battle accounts are marked `未知`, and bots are labeled `电脑`, excluded from tier counts):

| Tier | Account WR | Default Color |
| :--- | :---: | :---: |
| **Top tier (`上等马`)** | `WR ≥ 56%` | Cyan `#00D4FF` |
| **Good (`中等马`)** | `52% ≤ WR < 56%` | Green `#22C55E` |
| **Average (`下等马`)** | `50% ≤ WR < 52%` | Gold `#EAB308` |
| **Below Avg (`偏弱`)** | `WR < 50%` | Red `#DC2626` |
| **Unknown / Bot (`未知` / `电脑`)** | Hidden, < 100 battles, or Bot | Slate `#475563` |

---

## Quick Install (Release ZIP)

Download the latest ZIP from **[Releases](https://github.com/PrinzEugenn/WOWS-Ingame-Monitor-MOD/releases)**, extract it, and double-click **`1-Install.bat`**.

### Prerequisites
1. **Python 3.10+** (check `Add python.exe to PATH` during installation).
2. **[ModForge](https://github.com/AndrewTaro/ModForge)** and **[TTaroModUtils](https://github.com/AndrewTaro/TTaroModUtils)** installed for your current game build (available via GitHub or Aslain's ModPack).
3. A free **Wargaming Public API Application ID** from [Wargaming Developer Room](https://developers.wargaming.net/) (optional — skipping it runs in offline roster-only mode).

### Setup & Uninstall
1. Close World of Warships and extract the Release ZIP to a permanent folder (**keep this folder** — the background companion runs from here).
2. Double-click **`1-Install.bat`**, confirm your game folder, paste your Application ID, and pick your server (`asia`, `eu`, or `na`).
3. Launch World of Warships as usual. After Windows sign-in, the windowless guardian waits in the background, starts stats sync when WoWS launches, and stops sync when the game exits.
4. **Full Uninstall**: Double-click **`2-Uninstall.bat`** to remove auto-start and delete the mod files from `res_mods`.
5. **Keep HUD, Disable Auto-Start Only**: Run `.\Install-AutoStart.ps1 -Uninstall`, then double-click `启动战绩同步.bat` manually before playing.

---

## How It Works & Fair Play

```mermaid
flowchart LR
    A["WorldOfWarships.exe"] -- "Launch / exit" --> B["companion_daemon.py<br/>(windowless guardian)"]
    B -- "Starts / stops" --> C["battle_stats.py<br/>(replays & log)"]
    C -- "Public stats lookup" --> D["Wargaming Public API"]
    C -- "Writes local XML" --> E["downbad-battle-stats.xml"]
    E -- "Stops polling once complete" --> F["Main.py + Unbound2 HUD"]
```

- **No Memory Reading / No DLL Injection**: The client mod only uses official `modsapi` and Unbound2 interfaces to display match roster and alive state. It never touches unspotted ships, torpedoes, or ballistics.
- **Official Public API Only**: Sends only your Application ID and player account IDs (or nickname lookup if an ID is missing) to Wargaming, and respects hidden profiles. Snapshots are written locally — nothing is sent to third-party servers.
- **Low Overhead**: Blur rendering turns off when hidden, in-game polling stops once the match snapshot is complete, and stats sync exits when WoWS closes.

---

## License (No Redistribution)

Released under **[All Rights Reserved — Personal Use Only (No Redistribution)](LICENSE)**:

- You may download and use this mod for personal, non-commercial use on your own machine.
- **Redistribution, re-uploading, mirroring, bundling into third-party modpacks, or commercial use is strictly prohibited** without written permission.
