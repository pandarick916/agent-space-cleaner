---
name: agent-space-cleaner
description: Agent 工作空间清理与文件整理。扫描 WorkBuddy / DSH / Codex / Claude Code / CodeBuddy 的家目录、用户项目工地、工具缓存三层足迹，生成单文件可视化报告；按类型、时间、风险让用户自己勾选；只做可还原隔离，确认后才永久清空。当用户说 AI 占空间、越用越卡、C/D 盘不够、清缓存/日志/旧会话/旧版本/重复文件、要清理清单、问某个目录能不能删时使用。
---

# 文件整理（Agent空间自清理）

## 一句话

**先看清 Agent 在你电脑上留了什么，再让用户自己决定清什么；只隔离、不默认删除。**

## 能力

| 能力 | 产物 | 是否改数据 |
|---|---|---|
| 只读体检 | 单文件 HTML 报告 + `scan.json` | 否 |
| 清理计划 | `plan-*.json`（逐文件，含原因/代价） | 否 |
| 执行前审计 | 路径/存在性/链接/保留项检查 | 否 |
| 彩排 | 复制到演练区，隔离→还原→哈希 | 否（只动副本） |
| 隔离 | `_relic_trash` + manifest | 是（可还原） |
| 永久清空 | 删除回收区 | 是（不可逆，需明确确认） |

## 路径约定

- `<skill>`：本 SKILL.md 所在目录（WorkBuddy 会自动替换）。
- 输出目录统一用 `%USERPROFILE%\AgentSpaceClean\out`，不要写进技能目录。不带 `--outdir` 时默认就写这里。
- 脚本：`<skill>\scripts\relic.py`；模板：`<skill>\scripts\template.html`。
- `status` / `restore --latest` / `purge --all` 会自己认这个输出目录（也认技能目录下的 `out\`）；`status` 第一行会打印用的是哪份体检数据。
- 不带子命令直接跑 `relic.py` 等于 `all`：只读体检 + 出报告，工地把当前目录当项目根。

## 一、只读体检

```bat
set OUT=%USERPROFILE%\AgentSpaceClean\out
mkdir "%OUT%" 2>nul
python "<skill>\scripts\relic.py" all --workspace "D:\你的项目" --outdir "%OUT%" --html "%OUT%\report.html" --fresh
```

打开 `report.html`，讲清：

1. 总足迹、家/工地/缓存三层占比。
2. 工地资产占比——这部分永远不动。
3. 四象限：右上别动、左上归档、右下可清、左下回收。
4. 每项的“删除代价”低/中/高。
5. 如果报告顶部出现「有 N 个目录这次没读进去」，先说明**总数是下限**：真实占用只会更多；这些目录通常是没权限（系统保护）、被程序占用、或路径太长。

## 二、清理计划

```bat
:: 缓存/日志/空目录/pycache
python "<skill>\scripts\relic.py" plan --select safe --scan "%OUT%\scan.json" --out "%OUT%\plan.json"

:: 项目组：备份 + 重复 + 旧版本 + 阶段目录
python "<skill>\scripts\relic.py" plan --select project --scan "%OUT%\scan.json" --out "%OUT%\plan-project.json"
```

规则：

- `safe`：只选可重建的缓存/日志/空目录/pycache。
- `project`：只选有“更新版/终版”的旧文件、旧备份、已确认重复、阶段目录。
- 最新版、终版、当前 `.skp`、同组保留副本永远不进计划。
- 阶段目录 / 盘根残留里只要出现源文件（.psd/.skp/.blend）、模型（.safetensors 等）、文档（.pdf 等），整个目录不进计划，列在计划的 `held_back` 里；`apply` 执行前还会再拦一次。这是「不整目录搬走资产」的硬规则。
- 计划是 JSON，不是删除动作。

## 三、执行前三关

### 关 1：审计

```bat
python "<skill>\scripts\relic.py" audit --plan "%OUT%\plan-project.json" --keep "%OUT%\keep-project.json"
```

必须看到“全部通过”。有冲突就停，不要改计划硬上。

### 关 2：彩排

```bat
python "<skill>\scripts\relic.py" rehearse --plan "%OUT%\plan-project.json" --max-mb 200
```

必须看到 `PASS n/n，哈希全等；原件未动`。

### 关 3：用户明确同意

- 展示计划：项数、总大小、每类代价。
- 用户说“执行/可以/清”才执行。
- 用户没明确说，只给计划，不动。

## 四、执行隔离

```bat
python "<skill>\scripts\relic.py" apply --plan "%OUT%\plan-project.json" --yes
```

- 同盘只 rename；跨盘 copy→verify→remove。
- junction 按真实路径处理。
- 运行中的 Agent 文件自动跳过。
- 每项写进 `manifest-*.json`，可还原。

## 五、回测

```bat
python "<skill>\scripts\relic.py" scan --workspace "D:\你的项目" --out "%OUT%\scan-after.json"
```

对照：

- 总量下降。
- 当前 `.skp` / 最新版 / 终版仍在。
- 计划内文件残留 0。
- 失败/跳过原因清楚。

如果 `verify.py` 不在技能包里，用 `scan` 的前后总量 + 资产 + 保留项人工核对。

## 六、永久清空

只有用户明确说“清空回收区 / PURGE”：

```bat
python "<skill>\scripts\relic.py" purge --all --yes
```

- 执行前后记录 C/D 剩余空间。
- 名义删除量和系统实测释放量分开报。
- 清空不可逆；执行前让用户确认清单。
- `purge --all` 会把「没有清单的旧批次」也列出来（1.0.4 及更早的清单覆盖问题留下的），确认后一起清空；10 分钟内可能还在写入的批次会跳过。

## 七、历史清理（对话/项目/附件/轨迹）

在报告「时间清理」里：

- 阈值：30 / 90 / 180 / 365 天或自定义。
- 范围：全部 / 对话 / 项目 / 附件 / 轨迹。
- 逐条勾，或“全选早于 X 天”。
- 下载 `history-plan.json`，先 `apply` 预演，再加 `--yes`。

不要自动全选；默认一项都不选。

## 八、故障处理

| 现象 | 处理 |
|---|---|
| `WinError 17` 跨盘 | 源是指向另一盘的 junction；脚本已用 realpath，确认版本 ≥1.0 |
| 移动失败但源还在 | 正常保护：同盘只 rename，失败不复制；换时间/关程序再试 |
| 清空后残留 | 长路径；用 `\\?\` 或 `rd /s /q` 清回收区目录 |
| 计划里出现当前文件 | `audit --keep` 应拦截；停，不要执行 |
| 状态显示旧批次 | 版本 ≥1.0 按批次名排序；重启/重新生成报告 |
| 报告说「有 N 个目录没读进去」 | 无权限 / 被占用 / 路径太长。总数是下限；关掉占用程序或管理员重跑，别把这些目录当成 0 |
| 跑过体检却说「还没体检过」 | 它会列出找过的目录；确认 `--outdir` 是不是 `%USERPROFILE%\AgentSpaceClean\out`，或直接带 `--scan <scan.json>` |
| 提示「找不到计划文件 / 回收区清单 / 体检数据」 | 路径写错、文件被挪走或手改坏了。命令已写出下一步：按提示重跑 `plan` / `all`，不要手改 JSON |
| 提示「不是有效 JSON」 | 文件被手改或只写了一半。重新生成；记事本存的带 BOM 也能读，别用别的编码另存 |
| 命令退出码 2 | 参数或文件不对，**没有动任何文件**。按提示改好再跑 |
| 命令退出码 1 | 有项移动/还原/清空失败，看它列的原因；失败项原件不动 |

## 九、安全边界

- 不删：资产、记忆、技能、插件、登录态、系统目录、当前工作目录。
- 不默认永久删除；`purge` 必须用户明确确认。
- 不上传、不联网；报告是本地单文件 HTML。
- 不确定就跳过，并在报告里写“跳过原因”。

## 参考

- `references/reliability.md`：B01–B14 事故与硬约束。
- `MARKETING.md`：市场上架文案与边界。
