# 可靠性手册：今天踩过的坑与硬约束

> 2026-11-30，Agent空间清理从“能跑”到“敢执行”的复盘。
> 这份文档不是故事，是下次改代码前必须读的约束清单。

---

## 1. 事故清单

| ID | 现象 | 根因 | 修复 | 回归 |
|---|---|---|---|---|
| B01 | npm 缓存移动失败后，盘上出现两份 2.17 GB | `shutil.move` 对目录先复制、再删源；`_logs` 被占用，删源失败，副本留下 | 同盘只 `rename`；失败保留源；绝不 copy-then-delete 目录 | `test_exec`：`failed move keeps source` / `leaves no dest` |
| B02 | WorkBuddy 14 项全部 `WinError 17 无法移到不同磁盘` | `C:\Users\<user>\.workbuddy` 是指向 `D:\<agent-data>\home` 的 junction；可见盘符是 C，真实数据在 D | 移动/校验/选回收区前统一 `realpath` | 实机 14 项重试 0 失败；`_allowed_src` 用 realpath |
| B03 | 历史扫描跑飞，10 分钟没结束 | 对每个一级子项分别递归 walk，同一批文件被反复遍历 | 每个历史根只 walk 一次，按一级子项聚合 | 扫描 13.8 秒；564 条可选 |
| B04 | 历史列表只剩“撤销/终端”小项，对话/附件被挤掉 | 全局按“最老”截断 800 条，旧小文件占满 | 按 scope 分桶，每类最多 250 条，再合并 | scope 计数：对话/项目/附件/轨迹都在 |
| B05 | 伪造清单可让 purge 删回收区外的文件 | `purge/restore` 只信 manifest 里的 `trash` | 路径必须在 `_relic_trash` 下；还原校验原路径根 | `test_exec`：`purge refuses outside trash` |
| B06 | 清完缓存后，状态仍显示 safe 20 项 / 10.3 GB | 状态优先读旧的 `plan-safe.json`；按 mtime 选最新清单 | safe 在 `plan-safe.json` 和 `plan.json` 中选更新者；清单按批次名排序 | 状态显示 3 项 / 49 MB |
| B07 | 项目组计划会搬走最新版/终版/当前 `.skp` | `versions/backups` 只按“旧”判断，没有全局保留项；嵌套目录重复计 | `project_keep_paths()` 保护最新/终版/当前 `.skp`/同组副本；嵌套去重 | 保留 111 项，0 个非阶段项进计划 |
| B08 | `purge --all --yes` 仍然只预演 | `purge_all()` 只认 `--interactive`，忽略 `--yes` | 增加 `yes` 参数并接线 | 本次 8 批 / 20.4 GB 实际清空 |
| B09 | 清空后回收区还剩 1.33 GB，报“目录不是空的” | 超长路径 + `shutil.rmtree` 未加长路径前缀 | `purge` 统一 `long_path()`；残片用 `\\?\` 删除 | 回收区 0 B |
| B10 | 清理成功后 `verify` 反而失败 | 硬编码“总量 > 70 GB”“检测器 >= 8 类”，清理后自然不满足 | 阈值改为 > 50 GB / >= 6 类 | `verify` 25 项 0 失败 |
| B11 | 用户勾 13.3 GB 项目组，实际只能安全动 4.4 GB | UI 展示的是“按文件名聚合”的量，包含当前/唯一版本；计划只动有更新版/终版的旧文件 | 执行前 `audit` + 保留项检查；计划与聚合量分开解释 | 206 项 / 4.4 GB，保留 111 项 |
| B12 | 清单名义 20.4 GB，系统实测释放约 46 GB | 名义是文件逻辑大小；系统实际释放还受回收区残留/文件系统统计影响 | 只报“名义 + C/D 实测”两个数，不互相替代 | 本次 C+3.1 / D+42.9；项目资产复核未变 |
| B13 | 清空后状态显示“最近批次 14 项 / 5.3 GB”，不是最后一批 | `_latest_manifest` 按 mtime，purge 会重写旧清单 | 改按批次名排序；已清空批次显示“已清空” | 状态/报告显示正确批次 |
| B14 | 用户 24 项清单与附件 `history-plan.json`（36 条 / 0.34 GB）不是同一批 | 两个入口各自生成计划，没有身份校验 | 执行前对账；数量/大小不一致就不混用 | 本次只执行 24 项中的具体项 |

---

## 2. 五条硬约束

1. **Realpath first**  
   任何“是否在根目录内”“是否同盘”“回收区放哪”的判断，先 `os.path.realpath`。  
   代码：`_move`、`_allowed_src`、`validate_item`。

2. **同盘只 rename**  
   同盘移动只允许 `os.rename` / `os.replace`；跨盘才 copy → verify → remove。  
   目录绝不 copy-then-delete。  
   代码：`_move`。

3. **归档不是删除**  
   `apply` 只进 `_relic_trash`；`purge` 必须显式 `--yes` 或输入 `PURGE`。  
   代码：`apply_plan`、`purge_manifest`、`purge_all`。

4. **保留项优先**  
   最新版、终版、当前 `.skp`、同组保留副本、当前工作目录、系统目录、reparse 点，一律不进计划。  
   代码：`project_keep_paths`、`validate_item`、`audit_plan(..., keep_path=...)`。

5. **先证后动**  
   `audit` → 保留项冲突检查 → `rehearse` → `apply` → `scan/postcheck`。  
   没有审计和彩排的项目组计划，不允许执行。

---

## 3. 标准执行流水线

```bat
:: 1) 生成计划
python relic.py plan --select project --scan out\scan.json --out out\plan-project.json

:: 2) 执行前审计（路径/存在性/链接/根目录）
python relic.py audit --plan out\plan-project.json --keep out\keep-project.json

:: 3) 彩排（复制到演练区 -> 隔离 -> 还原 -> 哈希）
python relic.py rehearse --plan out\plan-project.json --max-mb 200

:: 4) 执行（只进回收区）
python relic.py apply --plan out\plan-project.json --yes

:: 5) 回测
python relic.py scan --workspace "D:\<workspace>" --out out\scan-after.json
:: 对照：总量下降、当前 .skp 仍在、计划内文件残留 0

:: 6) 确认后才永久清空
python relic.py purge --all --yes
```

---

## 4. 代码地图

| 约束 | 代码位置 | 作用 |
|---|---|---|
| 真实路径 | `_move`, `_allowed_src`, `validate_item` | junction / 跨盘判断 |
| 只 rename | `_move` | 防止复制残留 |
| 历史单遍 | `scan_history`, `walk_grouped` | 防重复遍历 |
| 分类配额 | `scan_history` 的 `buckets` | 防小项挤掉大项 |
| 保留项 | `project_keep_paths` | 最新/终版/当前 `.skp` |
| 嵌套去重 | `build_plan` 的 `dirs` 过滤 | 阶段目录覆盖子项 |
| 审计 | `audit_plan` | 路径 + 保留项冲突 |
| 清空校验 | `purge_manifest`, `purge_all` | 只删回收区；`--yes` 生效 |
| 长路径 | `long_path()` 在 purge/move 中 | 防 `WinError 145` 残片 |
| 双口径 | `purge` 的 `space_before/after` | 名义 vs 实测 |

---

## 5. 回归测试

`app/test_exec.py` 已覆盖：

- 计划五类：safe / backups / dups / versions / empty
- 资产与会话不进计划
- 移动失败：源在、目标不存在（B01）
- 还原后哈希一致
- 清空只删回收区；伪造清单拒绝（B05）
- 双口径字段存在
- 最新备份/终版进入保留项（B07）
- `audit` 通过；保留项冲突时拒绝
- 真实机：junction 14 项重试 0 失败（B02）

`app/verify.py` 覆盖 25 项：数据/报告/入口/隔离清单/编译，阈值已适配清理后的真实状态（B10）。

---

## 6. 已知边界

- **名义 vs 实测**：测试环境清单 20.4 GB，系统实测释放约 46 GB。以 C/D 剩余空间为准；差额原因待继续观察，不把名义当实测。
- **历史扫描**：只到一级会话/项目/附件项；还没到“会话里的单个附件文件”。
- **历史计划身份**：两个入口（Clinic 复制、时间清理下载）可能生成不同批次；执行前必须对账数量/大小。
- **junction 还原**：当前按真实路径还原；`C:\...\ .workbuddy` 这类 junction 仍会指回 D 盘，验证时以真实路径为准。
- **purge 后不可还原**：`purge` 是唯一不可逆动作；执行前必须确认回收区清单。

---

## 7. 变更记录

- 2026-11-30：首版；覆盖 B01–B14，新增 `audit --keep`、realpath 移动、保留项、长路径清空、批次名排序。
