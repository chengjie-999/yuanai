# 当前会话交接单

> 维护纪律（2026-11-22 立规）：**每次 commit 时更新下面三行**——新会话启动/压缩时钩子会自动把本文件注入上下文，无缝接续。压缩前的完整对话另有全量存档（data/session-archive/，gitignore）。

## 当前任务

T23-P0 + T23-P1 全部落地并提交（本会话两批），**本会话收尾；T23-P2 待新会话开工**。

## 最近改动

- T23-P0（`3e66098`）：安全止血六项（模型分配/音色 require_admin、/agent/usage 绑定推导、svgSanitize.ts + 真机验证脚本、知识库图片归属、XFF 内网采信、LLM 代理审核+配额 300/天）
- T23-P1（`a0fee54`）：正确性五项（资金锁行原子化 purchase_subscription_atomic/record_script_call_charged、级联补四表、候选 claim/finish/revert 状态机 + accepting 10 分钟惰性恢复、流竞态 controller 双重校验 + drain 后移、订阅/verified 北京墙钟）
- 测试：P0 17 项 + P1 10 项（三连跑幂等）；全量 1076 过（仅既有 flaky drain_buffer，基线同败已对照）；tsc + build 过
- 本地服务：后端 8000 已重启加载新代码；前端 5173 已拉起

## 下一步

- **T23-P2 技术债**（方案 `plans/audit-fix-2026-11.md` §P2 十一项：SYSTEM_PROMPT_BASE 死代码/鉴权收口/agent_remote 统一/pubmed RFM 双份收口/_preflight 抽取/models.json 写锁/冻结态缓存/分层倒置/候选归档接线/Ruff+import-linter+Semgrep）——新会话开工
- 之后 T24 CLAUDE.md 瘦身（745→≤200 行）；T25 委派借鉴待 T23 全清后评估
- 前端 dev server（5173）在跑，重启/关闭按用户需要
