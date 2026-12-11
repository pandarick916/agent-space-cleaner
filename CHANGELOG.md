# 更新日志

| 日期 | 版本 | 改了什么 | 证据 |
|---|---|---|---|
| 2026-12-11 | 1.0.5 | 同一秒内连做两次隔离不再覆盖上一批清单；purge --all 会列出并清掉没有清单的旧批次（清完不再留垃圾） | test_exec FAILURES 0（90 项）；verify 0；validate_market PASS |
| 2026-12-09 | 1.0.4 | 阶段目录/盘根残留里只要有源文件、模型或文档，整个目录不再进计划（列在 held_back），apply 执行前再拦一次 | test_exec FAILURES 0（82 项）；verify 0；validate_market PASS |
| 2026-12-07 | 1.0.3 | 体检报告会写明「有 N 个目录没读进去」，总数不再假装完整；无权限/被占用/路径太长的目录不再静默漏掉 | test_exec FAILURES 0（75 项）；verify 0；validate_market PASS |
| 2026-12-05 | 1.0.2 | 体检结果默认写到 %USERPROFILE%\AgentSpaceClean\out；status / restore --latest / purge --all 都能找回来；不带子命令直接跑也能出报告 | test_exec FAILURES 0（69 项）；verify 0；validate_market PASS |
| 2026-12-02 | 1.0.1 | 计划/清单文件找不到或写坏时给一句人话加下一步，不再抛 traceback；失败真返回非零退出码 | test_exec FAILURES 0（52 项）；verify 0；validate_market PASS |
| 2026-11-30 | 1.0.0 | 首个市场上架版（¥10 买断，个人使用授权）：三层足迹体检、四象限、目录下钻、删除代价高亮、时间清理、项目组审计/彩排/隔离、可还原清单、可靠性手册 | `validate_package` PASS；`test_exec` 全过；`verify` 25 项 0 失败；真机 300+ 项 / 约 17 GB 隔离，0 失败 |
