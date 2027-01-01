# Changelog

| Date | Version | What changed | Evidence |
|---|---|---|---|
| 2027-01-02 | 1.0.18 | 深度：无产品逻辑改动；体验/SEO：补用户高频搜索词到官方 keywords（C盘红了/清理C盘/C盘瘦身/磁盘空间不足/旧版本清理/重复文件清理/误删恢复/WorkBuddy占空间 等，37 条中英） | test_exec FAILURES 0（134 项）；verify 0；validate_market PASS（含 keywords 守卫）；PII 0 |
| 2027-01-01 | 1.0.17 | 深度：清空后实测对账——purge 在清单里记每盘 reconcile（before/after/delta/nominal/tolerance），差额 > max(5%,64MB) 标 mismatch 并写原因；体验：purge 预演提示下一步「purge --latest --interactive 逐批输入 PURGE 确认」 | test_exec FAILURES 0（134 项）；verify 0；validate_market PASS（含 keywords 守卫）；PII 0 |
| 2026-12-30 | 1.0.16 | 深度：断点恢复——apply 开始先写清单、每搬一项更新并 fsync；新增 recover --latest / --manifest 把中断时已搬项按清单还原（status 标 recovered）；体验：首屏范围说明补一句：想追回已隔离的东西用 restore --latest，中途中断用 recover --latest | test_exec FAILURES 0（131 项）；verify 0；validate_market PASS（含 keywords 守卫）；PII 0 |
| 2026-12-28 | 1.0.15 | 深度：配对族保护——当前 .skp 已改过（与旧 .skb 大小不同）或不在计划里时，旧 .skb 不单独搬（计划阶段 held_back + apply 再拦一层）；体验：快照行补「删了会怎样」说明（只少一份目录照片，不影响项目文件） | test_exec FAILURES 0（125 项）；verify 0；validate_market PASS（含 keywords 守卫）；PII 0 |
| 2026-12-25 | 1.0.14 | 深度：文件树快照（file-tree-manifests）按最后活动月份归组——每个月一行、字节数为该月合计（原条目明细仍在 scan 里）；体验：报告「时间清理」里快照显示成「2026-06 文件树快照」月份行，和图片附件一个样子 | test_exec FAILURES 0（120 项）；verify 0；validate_market PASS（含 keywords 守卫）；PII 0 |
| 2026-12-24 | 1.0.13 | 深度：图片附件（blobs）按最后活动月份归组——每个月一行、字节数为该月合计（原哈希桶明细仍在 scan 里）；体验：报告「时间清理」里附件显示成「2026-06 图片附件」这样的月份行，一眼看出哪个月的附件最占地方 | test_exec FAILURES 0（117 项）；verify 0；validate_market PASS（含 keywords 守卫）；PII 0 |
| 2026-12-23 | 1.0.12 | 深度：旧版本族改成按「同目录+同名」分组——a\final_v1 与 b\final_v1 不再互相当旧版本清；体验：首屏三数字下面补一句范围说明：只算一键安全清理项，项目旧版本/重复/阶段目录要自己勾了才算 | test_exec FAILURES 0（115 项）；verify 0；validate_market PASS（含 keywords 守卫）；PII 0 |
| 2026-12-21 | 1.0.11 | 深度：无产品逻辑改动；体验/SEO：补官方 keywords 搜索标签 25 条（C盘满了怎么办/C盘清理/磁盘清理/旧版本/重复文件/旧会话...中英）+ WORKBUDDY-SEO.md 机制调研 | test_exec FAILURES 0（110 项）；verify 0；validate_market PASS（含 keywords 守卫）；PII 0 |
| 2026-12-21 | 1.0.10 | 深度：无（本轮只做 SEO）；体验：市场文案改成用户会搜的词——C盘满了/清缓存/旧版本/可还原，标签改「磁盘清理」，并加 SEO 守卫防跑丢 | test_exec FAILURES 0（110 项）；verify 0；validate_market PASS（含 SEO 守卫）；PII 0 |
| 2026-12-21 | 1.0.9 | 深度：报告首屏加三数字——总足迹之外给出「真正能腾出」（safe 计划 reclaim 口径）和「资产不动」；体验：首屏一行说清能腾出多少、多少项现在动不了 | test_exec FAILURES 0（110 项）；verify 0；validate_market PASS；PII 0 |
| 2026-12-18 | 1.0.8 | 深度：会话工作区按会话展开（workspace/sessions 不再塌成一行 sessions）；体验：会话行显示「会话 前8位」+ 文件数 | test_exec FAILURES 0（105 项）；verify 0；validate_market PASS；PII 0 |
| 2026-12-16 | 1.0.7 | 深度：三条排除——依赖包目录不再算旧版本、运行中的 Agent 相关项进 blocked、链接不计数；体验：plan 把动不了的原因按条列出（不算进真能腾出） | test_exec FAILURES 0（103 项）；verify 0；validate_market PASS；PII 0 |
| 2026-12-14 | 1.0.6 | 深度：计划合计改成「真能腾出」（按分配大小+硬链接去重+按盘），动不了的项单列不计入；体验：plan 直接印出 名义/真能腾出/按盘，状态里也标「可腾出」 | test_exec FAILURES 0（98 项）；verify 0；validate_market PASS；PII 0 |
| 2026-12-11 | 1.0.5 | Two quarantines within the same second no longer overwrite the previous manifest; `purge --all` lists and clears old batches that have no manifest (no residue left behind) | `test_exec` FAILURES 0 (90 items); `verify` 0; `validate_market` PASS |
| 2026-12-09 | 1.0.4 | If a stage folder or drive-root residue contains source files, models or documents, the whole directory stays out of the plan (listed under `held_back`); `apply` blocks it again before executing | `test_exec` FAILURES 0 (82 items); `verify` 0; `validate_market` PASS |
| 2026-12-07 | 1.0.3 | The report states "N directories could not be read" instead of pretending the total is complete; unreadable, locked and over-long paths are no longer dropped silently | `test_exec` FAILURES 0 (75 items); `verify` 0; `validate_market` PASS |
| 2026-12-05 | 1.0.2 | Scan output defaults to `%USERPROFILE%\AgentSpaceClean\out`; `status` / `restore --latest` / `purge --all` all find it; running with no subcommand also produces a report | `test_exec` FAILURES 0 (69 items); `verify` 0; `validate_market` PASS |
| 2026-12-02 | 1.0.1 | A missing or corrupted plan/manifest now yields a plain-language message plus the next step instead of a traceback; failures really return a non-zero exit code | `test_exec` FAILURES 0 (52 items); `verify` 0; `validate_market` PASS |
| 2026-11-30 | 1.0.0 | First marketplace release: three-layer audit, four quadrants, directory drill-down, delete-cost highlighting, time-based cleanup, project audit / rehearsal / quarantine, restorable manifests, reliability handbook | `validate_package` PASS; `test_exec` all green; `verify` 25 items 0 failures; 300+ items / about 17 GB quarantined on a real machine with 0 failures |
