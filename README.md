# Blu-ray Menu Map

把蓝光原盘的**菜单层级和按钮文字**对应到本地 **`.m2ts` 文件名**。这是一个给智能体使用的 [Skill](SKILL.md)，附带本地解析脚本和 VLC MCP 扩展。分析时先查盘内导航，再用 VLC 核实画面与高亮，通常无需逐个播放视频。

Agent skill for mapping Blu-ray menu labels, chapters and extra features to local M2TS files. Start with [SKILL.md](SKILL.md) for the English workflow.

## 安装

把整个仓库放在智能体的技能目录下，目录名保持为 `bluray-menu-map`。例如，在 Windows PowerShell 中使用 Codex 默认技能目录时，可以运行以下命令。

```powershell
git clone https://github.com/AliceTeaParty/bluray-menu-map.git "$HOME\.codex\skills\bluray-menu-map"
Set-Location "$HOME\.codex\skills\bluray-menu-map"
npm ci --prefix tools/vlc-mcp --ignore-scripts --no-audit --no-fund
```

重新加载技能或开启新会话。其他客户端可将仓库克隆到任意可写位置，让智能体从根目录读取 `SKILL.md`。配套脚本按需启动两个 stdio MCP 服务，无需注册常驻服务。

| 能力 | 所需环境 |
| --- | --- |
| 离线解析与菜单图重建 | Python 3.10+，仅用标准库。只做离线分析时可跳过 npm 安装。 |
| VLC 菜单导航与状态 | Node.js 22.12+、npm、带蓝光和 Lua HTTP 插件的 VLC 3.x |
| 读取带高亮的合成画面 | 已在 Windows 和 VLC 3.0.21 上验证。需要 FFmpeg 在 PATH 中，以及 VLC 的 clone、Direct3D11 和 YUV 插件。 |

## 使用

给智能体提供可直接读取的原盘根目录或 `BDMV` 文件夹。智能体需要能运行本地命令并查看图片。可以直接这样提问。

> 用 $bluray-menu-map 分析「原盘目录」。用 VLC MCP 核对菜单，把每个菜单项对应到本地 m2ts。只列文件名，保留原文和层级，另外列出接播片段、菜单素材和没对应上的文件。完成后退出测试 VLC。

下面的示例使用虚构文件名，展示为什么一个按钮可能对应多个片段，多个章节也可能共用同一文件。

| 菜单或用途 | 文件名 | 关系 |
| --- | --- | --- |
| 主菜单 → 播放 | `01020.m2ts` → `01045.m2ts` | 正片及自动接播 |
| 主菜单 → 章节 → 序章、第一章 | `01020.m2ts` | 同一文件中的不同起点 |
| 主菜单 → 特典 → 访谈 | `01130.m2ts` | 独立入口 |
| 主菜单背景 | `01981.m2ts` | 循环背景，无独立播放按钮 |

## 工作方式和边界

- [离线解析](references/evidence.md)读取索引、HDMV 指令、播放列表、章节和交互图形。结果保存在盘外的新目录。先看 `overview.txt`，按需查 `disc.json` 和各页灰度图。脚本提供按钮坐标与落点，智能体负责读图识别文字。
- [实时核对](references/vlc.md)启动独立、静音的空白 VLC 窗口。所有媒体操作经过 MCP。用 VLC 合成后的视频帧检查高亮，不截取桌面，不模拟系统键鼠。工具仅管理自己启动的播放器，退出后保留安装的工具。
- 其他平台可尝试 `--status-only`，配合静态图核对。脚本不执行 BD-J，不处理受保护内容。对运行时分支、缺失文件、重叠按钮和不可读页面，报告能验证的部分及剩余疑点。
- 原盘、画面和分析结果应仅留在本机。运行时的临时口令可能对有权查看本机进程参数的程序可见。请勿公开运行日志或播放器命令行。

## 测试

在仓库根目录完成 npm 安装后运行。测试使用合成的光盘结构和本机模拟端点，无需原盘或启动 VLC。

```sh
python -m unittest discover -s tests -v
node --test tests/mcp.test.mjs
```

## 上游与许可

配套工具锁定 [QuantumNovice/vlc-mcp](https://github.com/QuantumNovice/vlc-mcp) 的 npm 包 [vlc-mcp-server@0.1.2](https://www.npmjs.com/package/vlc-mcp-server/v/0.1.2)，对应[源代码提交 ebd010d](https://github.com/QuantumNovice/vlc-mcp/commit/ebd010ddb26d2b8ad086f7911569ab1f63e09602)。原包保持不变，新增的[配套 MCP](tools/vlc-mcp/menu.mjs) 复用其 VLC 客户端，提供光盘菜单导航、合成画面读取和测试播放器退出功能。

上游版权为 Copyright (c) 2026 Shah Syed Haseeb，保留 [MIT 许可全文](tools/vlc-mcp/LICENSE.upstream)。其他依赖沿用各自许可。本仓库新增的 Skill、代码、测试和文档暂未指定许可。
