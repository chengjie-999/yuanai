# 当前会话交接单

> 维护纪律（2026-11-22 立规）：**每次 commit 时更新下面三行**——新会话启动/压缩时钩子会自动把本文件注入上下文，无缝接续。压缩前的完整对话另有全量存档（data/session-archive/，gitignore）。

## 当前任务

T23（P0+P1+P2）+ T24 + T25 全部完成并提交（本会话），**看板审计线清零**。

## 最近改动

- T23-P0（`3e66098`）安全止血六项；T23-P1（`a0fee54`）正确性五项；T23-P2+T24+T25（`4a41572`）技术债十项+CLAUDE.md 瘦身 746→90 行（细节拆 docs/ 五文件）+ T25 排期评估定稿
- 本批新增工具链：ruff.toml + .pre-commit-config.yaml + scripts/audit_sweep.py（四维扫描 A-F 防回流，全绿基线）；ruff 安全修复 161 处，剩余 238 存量渐进清零
- 踩坑登记：ruff --fix 删函数内 root_path 导入=测试 monkeypatch 注入点（已恢复加 noqa）；notebook 按 cell 判定会误删跨 cell import（已排除）
- 测试：全量 1076 过（仅既有 flaky drain_buffer，基线同败）；tsc + build 过
- 本地服务：后端 8000 在跑（需重启加载 P2 代码）；前端 5173 在跑

## 下一步

- 看板剩余线（用户拍板优先级）：T7 娱乐生图（需确认方舟账号+限额护栏同日上线）/ T12 合规运营（运营侧）/ T1 打包批次真机验证（需打包批次）
- T25 委派四缺口已评估排期（③→①+②→④），待用户拍板立项
- 既有 flaky drain_buffer（token_usage 同源）挂账：共享 usage 缓冲跨测试残留，全量跑时偶发，单跑过
