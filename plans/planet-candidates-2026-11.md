# 对话沉淀候选区设计（T6-P1，2026-11-20 立项）

**状态**：✅ 已落地（2026-11-21）：生成链（candidate_worker.py，护栏同折叠）+ 端点（list/accept/reject/rollback）+ 前端（星球页候选区卡 + 对话页轻提示）；测试 test_candidates.py 9 项。§五第 4 步「候选→导图节点晋升」挂账（v1 只做线性笔记）。
**T32 人话化改版（2026-12-02）**：用户拍板「频率太高、全是 md 符号、要以人看得懂的形式体现（文字→图片→视频）」——候选区/星球笔记/编辑器改 DiagramMdContent 分段渲染（markdown 排版 + mermaid/svg/html 图块直渲，符号不再裸露）+ 提示词按内容配 1-2 张图（表格/mermaid 白名单/html）+ 频率整改（同会话 pending 未清不再生成、每日上限 5→2、阈值 8 条/1600 字、skip 宁缺毋滥）。详见 `plans/candidate-humanize-2026-12.md`。
**愿景归属**：知识星球大融合 P1——「对话晋升知识」（NotebookLM 借鉴）；
P0 记忆可见化已完成（来源行 + 点回对话）。
**核心原则（沿用愿景三原则）**：AI 写回提案制——AI 永不直写人的正文，
产出落候选区，人一键采纳/拒绝/回滚；复用「只归档不删除」纪律。

## 一、目标

对话结束后，AI 自动生成**候选笔记**（摘要 + 来源引用 + 建议归属）进入候选区；
用户确认后晋升为星球笔记（或导图节点）。候选区独立存储，不污染正文。

## 二、数据模型（candidate_notes 表，迁移 0038 待建）

| 列 | 类型 | 说明 |
|---|---|---|
| id | int PK | |
| user_id | int idx | 归属用户 |
| session_id | varchar(36) idx | 来源会话 |
| title | varchar(200) | 候选标题 |
| summary | TEXT | 摘要正文（AI 生成的候选笔记） |
| source_refs | TEXT | JSON：来源消息引用 [{msg_id, snippet}] |
| suggest_planet | varchar(100) | 建议归属星球名（可空=新星球建议） |
| suggest_map | varchar(100) | 建议挂靠导图（可空） |
| status | varchar(16) | pending / accepted / rejected / archived |
| accepted_planet_id | int | 晋升后的星球 id（accepted 时填） |
| accepted_note_id | int | 晋升后的笔记 id |
| create_time | TIMESTAMP | |

**状态机**：pending →（人确认）accepted（生成星球笔记）/ rejected（保留可见，可反悔重采）→ archived（过期清理，只归档不删除）。

## 三、生成链路（触发与实现）

1. **触发**：/chat/save 落库后 fire-and-forget（与记忆折叠 worker 同模式）——新建独立 `candidate_worker.py`；护栏同折叠：会话条数 ≥6 或字数阈值才调 LLM、每用户每日 ≤5 条候选、in-flight 防重、异常全吞、Redis 节流（`cand_gen:{uid}` 每会话每日一次）。
2. **生成**：豆包 lite（CANDIDATE_MODEL，settings 可配，选择链 env → 后台分配 → 默认）读最近会话摘要 → 输出 JSON {title, summary, suggest_planet, source_refs}；失败静默（对话不受影响）。
3. **来源引用**：复用会话消息 msg_id（#30 已落地）——summary 生成时提示词带「最近 6 条消息（含 id）」，输出引用 id 列表；前端「查看来源」点回对话（/chat?sid= 深链已有）。

## 四、采纳链路（人确认）

- **入口**：知识星球页「候选区」卡（badge 显示 pending 数）；对话完成后气泡可选提示「已生成 1 条候选笔记」轻量入口（不打扰——只小字链接，符合文字最小化规范）。
- **采纳**：`POST /api/v1/planet/candidates/{id}/accept` → 调既有星球笔记创建链（planet_notes 落库 + Milvus 索引）→ status=accepted + 回填 id；新星球建议则先建 planets。
- **拒绝/回滚**：`POST /candidates/{id}/reject`（保留可见）；accepted 后回滚 = 删除晋升的笔记 + 候选回 pending（只归档不删除的例外——用户明确反向操作）。

## 五、实现分步（第一批起按序）

1. 迁移 0038 + db 方法（增删改查 + 状态机）【骨架，测试先行】
2. 云端端点（list/accept/reject，JWT 归属校验）+ candidate_worker 生成链
3. 前端候选区卡（星球页）+ 采纳/拒绝/回滚 + 对话完成轻提示
4. 挂账：候选 → 导图节点晋升（先只做线性笔记）

## 六、边界与安全

- 候选区只读可见本人；accept 时校验 user_id
- AI 生成内容按 C5 标识（候选区展示附「AI 生成」徽标）
- 候选过期归档：pending 超 30 天 → archived（rejected 保留）
- 与折叠记忆的关系：记忆=可变事实（短），候选=长文笔记（晋升星球）——分层不合表原则，互不覆盖
