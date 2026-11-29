# WOWS Ingame Monitor MOD (`DownBadBattleStats`)

**在《战舰世界》局内按住鼠标中键，即刻弹出原生磨砂玻璃战绩面板**——无需切屏、不阻塞 WASD 转舵、随游戏自动启停、不读内存、可一键无痕卸载。

![HUD 功能示意预览](docs/hud-preview.jpg)
*▲ 局内战绩 HUD 纯合成视觉示意图（图中玩家名与数据均为虚构样例，不含真实玩家信息；默认按住鼠标中键呼出、松开自动淡出，全程不影响开船操作）*

---

## 一眼看懂它能做什么

| 场景痛点 | 本 Mod 的解决方式 |
| :--- | :--- |
| **切屏 / 副屏查战绩太分心** | 游戏内原生 **Unbound2 磨砂玻璃 HUD**，按住 **鼠标中键** 瞬间查看、松开即隐藏，不抢键盘焦点。 |
| **看不出双方整体实力差** | 顶部直出两队均胜/均伤对比，右侧可折叠 **Match Summary** 展示分档人数条与按舰种（BB/CA/DD）的高手对位。 |
| **局中快速识别关键目标** | **本人行高亮**、**军团标签**、**阵亡自动褪色**、**隐藏档案/电脑清晰标注**，默认按游戏原生 `Tab` 列表顺序排列。 |
| **每次开游戏还要手动开黑框** | 内置 `pythonw.exe` 静默守护进程，开游戏自动识别目录与版本号并同步战绩，**关游戏毫秒级自动退出**。 |

### 胜率分档图例（100% 按账号随机战胜率，满 100 场起评）

| 分档 | 账号胜率 | 视觉标识 | 说明 |
| :--- | :---: | :---: | :--- |
| **上等马** | `≥ 56%` | 🟣 / 🔵 高亮色 | 核心强力玩家，同步列入右侧舰种对位 |
| **中等马** | `52% – 55.9%` | 🟢 绿色 | 稳定主力水平 |
| **下等马** | `50% – 51.9%` | 🟡 琥珀色 | 普通及格水平 |
| **偏弱** | `< 50%` | 🔴 柔和红 | 偏弱或新手阶段 |
| **隐藏 / 场次不足 / Bot** | — | ⚪ 灰标 | 尊重隐私设置或样本不足，不强行定档 |

---

## 工作原理

```mermaid
flowchart LR
    A["WorldOfWarships.exe"] -- "进程启停触发" --> B["companion_daemon.py<br/>(无窗口守护进程)"]
    B -- "自动拉起 / 退出" --> C["battle_stats.py<br/>(读录像与日志)"]
    C -- "仅查询公开历史战绩" --> D["Wargaming Public API"]
    D -- "两阶段渐进写入" --> E["downbad-battle-stats.xml"]
    E -- "本地轮询，齐备即停" --> F["Main.py + Unbound2 HUD<br/>(游戏内磨砂玻璃面板)"]
```

- **零常驻开销**：HUD 隐藏时关闭实时模糊渲染；对局数据齐备后游戏内 `Main.py` 自动停止轮询；游戏关闭后外部同步进程自动销毁。
- **自由定制**：按住 `Ctrl` 点击面板右上角齿轮，可调节宽高、缩放比例、快捷键（中键 / `` ` `` / `F8` / `F9` / `Home`）与右侧栏折叠状态。

---

## 公平竞赛与隐私安全

- **零内存读取 / 零 DLL 注入**：客户端仅使用官方 `modsapi` 与 Unbound2 公开接口展示本局名单与存活状态，绝不触碰未点亮敌舰、鱼雷、弹道等任何违规信息。
- **仅调用 Wargaming 官方公开 API**：使用你本人申请的免费 WG `Application ID`，内置限流与缓存，完全尊重玩家的「隐藏档案」设置。
- **数据 100% 留在本地**：战绩快照与日志仅存于本机，不上传任何第三方服务器。

---

## 快速安装（3 步上手）

### 前置条件
1. **Python 3.10+**（Windows 安装时勾选 `Add python.exe to PATH`，含标准 `pythonw.exe`）。
2. 当前游戏版本已安装 **[ModForge](https://github.com/AndrewTaro/ModForge)** 与 **[TTaroModUtils](https://github.com/AndrewTaro/TTaroModUtils)**。
3. 在 [Wargaming Developer Room](https://developers.wargaming.net/) 申请一个免费的 `Application ID`，在仓库根目录新建文件 **`application-id.local`** 并仅写入该 ID（也可设置环境变量 `WOWS_APPLICATION_ID`）。

### 安装与启停命令
在仓库根目录打开 PowerShell（先退出游戏，替换为你本机的游戏路径与 `bin/` 下最新数字版本号）：

```powershell
# 1. 安装游戏内独立 HUD（不改动任何原生游戏文件）
.\Install-Mod.ps1 -GameDir "C:\Games\World_of_Warships" -Build "13533378"

# 2. 启用随游戏自动启停的静默守护（asia / eu / na）
.\Install-AutoStart.ps1 -Region asia
```

之后正常启动游戏即可。常用管理与无痕卸载命令：

```powershell
# 查看守护状态
.\Install-AutoStart.ps1 -Status

# 完全无痕卸载（移除自启 + 清理全部客户端文件）
.\Install-AutoStart.ps1 -Uninstall
.\Install-Mod.ps1 -GameDir "C:\Games\World_of_Warships" -Build "13533378" -Uninstall
```

*(如不想注册自启，也可每次开游戏前手动双击 `启动战绩同步.bat` 或运行 `.\Start-Companion.ps1 -Region asia`。)*

---

## English Overview

**WOWS Ingame Monitor MOD** brings a native frosted-glass **Unbound2** battle stats HUD directly into World of Warships. Hold **Middle Mouse Button** in battle to inspect both teams' account & ship stats without interrupting WASD steering or alt-tabbing.

- **Fair Play & Privacy**: Zero memory reading, zero DLL injection; uses official `modsapi` + Wargaming Public API only; all data stays local.
- **Quick Setup**: Install Python 3.10+, ModForge, and TTaroModUtils → save your free WG `Application ID` in `application-id.local` → run `Install-Mod.ps1` and `Install-AutoStart.ps1 -Region asia|eu|na`.

---

## 版权与许可（禁止再分发）

本项目采用 **[All Rights Reserved — Personal Use Only (No Redistribution)](LICENSE)** 协议：

- **允许**：个人下载并在本人电脑上用于《战舰世界》非商业个人使用。
- **严禁再分发**：未经作者明确书面许可，**禁止任何形式的二次分发、搬运、镜像、重打包（含整合进第三方 ModPack）或商业用途**。
