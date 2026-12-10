**简体中文** | [English](README.en.md)

# WOWS Ingame Monitor MOD (`DownBadBattleStats`)

> **当前适配版本**：World of Warships **`15.11.0`**（Build `13699633`） · Mod `v0.5.0`

打随机战时，我想直接在局内看一眼双方战绩，不用切屏也不用盯副屏。默认**按住鼠标中键**显示面板，松开自动收起，不拦截 WASD 开船操作。

![局内战绩 HUD 实机截图](docs/hud-preview.png)
*▲ 局内实机截图（所有玩家名称与军团标签均已打码处理）*

---

## 局内能看到什么

- **双方阵容总览**：顶部直接显示两队的账号/单舰场次加权平均胜率与加权均伤。
- **逐人战绩列表**：默认跟游戏内 `Tab` 列表顺序一致，展示军团标签、账号与当前船胜率、场次和均伤；自己那一行有高亮，阵亡玩家会自动变暗。
- **可折叠右侧统计栏**（默认关闭）：展开后按分档对比两队人数，并按舰种列出双方的上等马。
- **灵活呼出与局内设置**：默认按住**鼠标中键**查看、松开收起；也可以点击统计图标固定面板、按 `Esc` 收起。按住 `Ctrl` 点入口图标/齿轮可直接在局内调整快捷键（`` ` ``、`F8`、`F9`、`Home` 或禁用）、宽高缩放、磨砂材质与分档配色。

<p align="center">
  <img src="docs/settings-preview.png" alt="局内设置面板截图" width="280" />
  <br />
  <em>▲ 局内设置面板实机截图（支持快捷键、尺寸缩放、磨砂暗度与配色实时生效）</em>
</p>

### 胜率分档说明
按账号随机战总胜率划分（满 100 场起评；档案隐藏、不足 100 场显示「未知」，电脑玩家标注为「电脑」，均不计入四档统计）：

| 分档 | 账号胜率 | 默认配色 |
| :--- | :---: | :---: |
| **上等马** | `WR ≥ 56%` | 青蓝 `#00D4FF` |
| **中等马** | `52% ≤ WR < 56%` | 绿色 `#22C55E` |
| **下等马** | `50% ≤ WR < 52%` | 金黄 `#EAB308` |
| **偏弱** | `WR < 50%` | 红色 `#DC2626` |
| **未知 / 电脑** | 档案隐藏、不足 100 场或 Bot | 灰蓝 `#475563` |

---

## 一键安装（直接下载 Release）

不想敲命令的话，直接从 **[Releases](https://github.com/PrinzEugenn/WOWS-Ingame-Monitor-MOD/releases)** 下载最新 ZIP，解压后双击 **`1-Install.bat`** 即可。

### 装前准备
1. **Python 3.10+**（安装时勾选 `Add python.exe to PATH`）。
2. 当前版本游戏内已安装 **[ModForge](https://github.com/AndrewTaro/ModForge)** 与 **[TTaroModUtils](https://github.com/AndrewTaro/TTaroModUtils)**（Aslain 整合包或作者 GitHub 均可获取）。
3. 一个免费的 **WG Public API Application ID**：登录 [Wargaming Developer Room](https://developers.wargaming.net/) 新建应用即可拿到（也可以先跳过，此时仅显示本局名单与舰船，不查历史战绩）。

### 安装与卸载
1. 先退出游戏，把 Release 压缩包解压到一个固定目录（**不要删掉这个目录**，后台同步脚本会从这里运行）。
2. 双击 **`1-Install.bat`**，按提示确认游戏目录、贴入 Application ID、选择区服（`asia` / `eu` / `na`）。
3. 装完正常开游戏即可。登录 Windows 后守护进程会在后台等游戏启动，关游戏时自动停止战绩同步。
4. **完整卸载**：双击 **`2-Uninstall.bat`** 移除自启并清理客户端 Mod 文件。
5. **只关自启、保留 HUD**：运行 `.\Install-AutoStart.ps1 -Uninstall`，之后每次开游戏前手动双击 `启动战绩同步.bat` 即可。

---

## 工作原理与安全性

```mermaid
flowchart LR
    A["WorldOfWarships.exe"] -- "启动 / 退出" --> B["companion_daemon.py<br/>(无窗口守护)"]
    B -- "拉起 / 停止" --> C["battle_stats.py<br/>(读录像与日志)"]
    C -- "查公开历史战绩" --> D["Wargaming Public API"]
    C -- "写入本地 XML" --> E["downbad-battle-stats.xml"]
    E -- "读完即停轮询" --> F["Main.py + Unbound2 HUD"]
```

- **不读内存，不注入 DLL**：客户端只用官方 `modsapi` 与 Unbound2 接口展示本局名单和存活状态，不触碰未点亮敌舰、鱼雷或弹道等违规信息。
- **仅调 WG 官方公开 API**：查询时只向 Wargaming 发送你的 Application ID 和玩家账号 ID（缺少账号 ID 时按昵称查）；开了隐私的玩家只显示「档案隐藏」。战绩快照由本地脚本写入本机，不上传任何第三方服务器。
- **低开销运行**：面板收起时关闭模糊渲染，本局数据齐备后游戏内即停止轮询，关闭游戏时自动结束战绩同步进程。

---

## 版权声明（禁止再分发）

本项目采用 **[All Rights Reserved — Personal Use Only (No Redistribution)](LICENSE)**：

- 仅限个人下载并在自己电脑上自用。
- **未经书面许可，禁止任何形式的搬运、二次分发、镜像，禁止整合进第三方 ModPack，禁止商用。**
