# 上下文治理方案（2026-11-22 立项，用户痛点「每次都担心上下文太长」驱动）

**状态**：✅ 已登记；hooks 基建已落地（本轮），CLAUDE.md 瘦身待开工。
**调研依据**：2026-11-22 官方文档/社区横评调研——auto-compact 默认拖到 ~96 万 token 才触发（上下文 30-40 万起质量已衰减）；压缩丢细节是用户焦虑的根源；CLAUDE.md 每会话固定注入是最大可削减成本。

## 已落地（本轮）

1. **PreCompact 存档钩子**（`scripts/hooks/context_guard.py` + 项目 settings.json）：压缩前把完整 transcript 落 `data/session-archive/`（gitignore）——压缩丢细节后仍可全量回溯，焦虑根源消除
2. **SessionStart 交接单注入**：压缩后自动把 `plans/current-session.md` 注入上下文（每次 commit 维护三行交接：改了什么/为何/下一步）——压缩不再是任务断层
3. **主动压缩阈值**：用户级 `autoCompactWindow: 200000`（20 万 token 触发，不拖到 96 万——质量衰减窗口前压）
4. **一会话一任务 + 交接纪律**：新任务 /clear 或新会话；强相关跟进才 /resume

## 待开工（T24）

**CLAUDE.md 瘦身**（745 行 ≈ 2-3 万 token/会话，最大固定成本）：
- 目标 ≤200 行硬约束：只留「项目概览/启动方式/不可妥协纪律/指针」
- 细节下沉：各功能历史细节 → docs/ 对应文档（终端指南/合规审计已有先例）
- 保持「单事实源」纪律：智能体面端点（T22）改指 docs/ 下的拆分文件，llms.txt 同步更新
- 验收：`/context` 实测 CLAUDE.md 占用下降 ≥60%；看板/方案/CLAUDE.md 三处状态同步改

## 不建议引入（调研结论）

- mem0/basic-memory：单人单项目已有 memory 目录 + MEMORY.md 索引（55 行，健康），引入徒增同步/隐私成本
- LLMLingua 类压缩：代码问答场景压缩 5 倍正确率降 6%，不进编码主链路
- CodeRabbit 等付费 AI 审查：现值低于 4 智能体自扫 + 免费 Semgrep/Ruff（T23-P2 工具化覆盖）

## 关联

- 工作流基础：[[cron-durable-mid-session-bug]]（定时任务教训）、仓库看板 todo-2026-11.md
- 事实源：`plans/current-session.md`（交接单，钩子注入）、data/session-archive/（转录存档）
