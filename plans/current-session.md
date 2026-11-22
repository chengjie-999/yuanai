# 当前会话交接单

> 维护纪律（2026-11-22 立规）：**每次 commit 时更新下面三行**——新会话启动/压缩时钩子会自动把本文件注入上下文，无缝接续。压缩前的完整对话另有全量存档（data/session-archive/，gitignore）。

## 当前任务

T23-P0 安全止血六项全部落地并提交（16 files），**本批收尾；T23-P1 待新会话开工**。

## 最近改动

- T23-P0 六项（commit `P0 安全止血`，本会话）：① PUT /auth/agent-models + /agent-voices 加 require_admin + MODELS 白名单（用户侧设置页两张分配卡移除）② /agent/usage user_id 强制设备绑定推导 ③ svgSanitize.ts 直渲前清洗 + 真机验证脚本（抓出 XML querySelector 大小写敏感真 bug）④ /knowledge/img 私有源归属校验 + SVG attachment/CSP 头 ⑤ get_client_ip 内网直连方采信 XFF + TRUST_PROXY_HEADERS 开关 ⑥ LLM 代理输入审核/每日配额 300/输出审核
- 测试：test_audit_fix_p0_2026_11.py 17 项 + 存量回归；全量 1067 过（既有 flaky drain_buffer 与本次无关，干净 HEAD 同败已对照验证）；tsc + build + eslint（svgSanitize 干净）过
- 待办队列：#9 T23-P1 正确性 / #10 T23-P2 技术债 / #11 T24 CLAUDE.md 瘦身

## 下一步

- **T23-P1 正确性**（方案 `plans/audit-fix-2026-11.md` §P1 五项：资金原子性/注销级联/候选事务/前端流竞态/时区）——新会话开工，一会话一批纪律
- 之后 T23-P2 技术债 → T24 CLAUDE.md 瘦身（T25 委派借鉴待 T23 全清后评估）
