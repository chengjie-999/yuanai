# T31 DeepSeek Harness 适配（本地终端第二形态）——调研已落地，待拍板开工

**立项**：2026-12-01 用户指令「除了 claude code，看看也适配一下 deepseek harness」。
**状态**：🔍 调研完成，方案骨架登记，待拍板开工（建议排在 T30 P2-10 C5 收尾之后）。

## Context

大方向定版（2026-11-15）：本地终端形态 = **Claude Code 终端 + 小元AI 本地 MCP**；yuan 终端降为无凭证用户的零依赖客户端。CC 桥接（`agent/claude_bridge.py`，cloud→本机 CC headless 双向流）与终端 CC 形态已落地。愿景方案 `plans/local-agent-vision-2026-11.md:58` 挂账项「本地 Agent 消费 dsh 生态」——本次立项即提前激活该挂账：除 Claude Code 外，把 DeepSeek Harness（dsh）适配为**本地终端第二形态**，让有 DeepSeek 凭证的用户用 DeepSeek 官方终端获得同等体验（凭证用户自持原则不变，与 CC 一致）。

## 调研结论（2026-12-01，来源见 §4）

**dsh 是什么**：DeepSeek 官方开源 agent 框架（2026-08 developer preview 首发，npm `@deepseek-ai/dsh`，latest 0.2.1-rc.2）。Cordis「一切皆插件」架构（模型/工具/沙箱/策略/UI 全插件化）。官方明示**仍处 pre-release、破坏性变更不承诺**。

**关键事实**（决定适配形态）：
1. CLI 是 launcher 非交互终端：`dsh --profile web`（浏览器 UI，默认 127.0.0.1:3080）/ `--profile headless "task"`（一次性任务：stdout 打最后一条非空助手文本，exit 0/1/130）
2. **headless 不流式**：无 token/工具事件流输出（与 CC `--output-format stream-json` 不同）——桥接观测形态需实测确认是否有 JSON/事件输出模式
3. **MCP 客户端即插件**：官方 `dsh-mcp-client` 支持 stdio/streamable-http，工具暴露为 `mcp__<server>__<tool>` → 小元AI 本地 MCP（stdio，`python -m agent.mcp_server`）**可直接接入** ✓
4. headless 每次 fresh Session，无续聊/OAR 子代理一次性 → 云端会话持久化须桥接层自己做映射（claude_bridge `SessionStore` 先例可抄）
5. 审批 fail-closed：headless 不挂交互终端，需授权的操作失败/挂起（与 CC 桥接审批流同性质）
6. 依赖 Node ≥ 20（部分路径 ≥ 22.19）、npx/npm；配置在 `$DSH_HOME`（Windows `%USERPROFILE%\.dsh\`）

## 适配三层面（草案，逐层递进）

### L1 dsh 终端形态（纯文档+验证，零代码）
用户本机 `npm i -g @deepseek-ai/dsh` → dsh 配置 DeepSeek API key（用户自持）→ 接入小元AI 本地 MCP 插件（stdio）→ dsh 内 `mcp__xiaoyuan__*` 发现+调用本地智能体。交付 = `docs/terminal-guide.md` 增补 dsh 安装/配 key/接 MCP 指南（普通用户路径，同 CC 指南纪律）。**前置验证**：本机实测 dsh headless + MCP stdio 跑通一个 `list_local_agents`。

### L2 云端桥接（对齐 claude_bridge）
新建 `agent/dsh_bridge.py`：独立 agent_id 连云端 WS Hub，chat_request → `dsh --profile headless` subprocess → stdout 一次性文本 → 映射 done 事件（无 token 流则补 heartbeat/progress 心跳防 SSE 300s 超时）。会话映射复用 SessionStore 模式。云端 `DshBridgeHandler` 同款 + 委派路由（@dsh 或关键词）。**前置验证**：headless 单任务实测（超时/退出码/输出截断上限）。

### L3 委派与观测（依赖 L2 实测结论）
若 dsh 无事件流输出 → 桥接只报终态（工具观测降级）；若有 JSONL 事件 → 映射 tool_start/tool_end（同 CC 桥接）。@dsh 定向路由 + 前端智能体清单注册。

## 风险清单（预登记）

- **pre-release 破坏性变更**：适配必须锁 npm 版本（0.2.1-rc.2），升级重验；适配层与 dsh 官方 contract 解耦（薄适配器）
- headless 无流式 → 用户体验降级（只有终态文本），L2 前实测确认输出形态
- headless 无续聊 → 云端桥接层做 session 映射
- 审批 fail-closed → 与 CC 桥接同口径（审批流，方案沿用）
- Node 版本门槛 → 安装指南写清（零门槛替代：无 Node 用户继续用 CC 终端/yuan 终端）

## 实施顺序（草案，拍板后细化）

1. **L1 实测**：本机 dsh headless + MCP stdio 验证（最小成本探路，峰谷执行）
2. **L1 文档**：terminal-guide 增补（普通用户路径）
3. **L2 桥接**：dsh_bridge.py + 云端 handler + 委派路由（锁版本薄适配）
4. **L3 观测**：按实测输出形态决定事件映射深度
5. 全量回归 + 交付（验收清单按 docs/acceptance-checklist.md 纪律）

## 来源

- DeepSeek Harness 官方手册（headless 契约/CLI launcher）：https://github.com/sandbaseai/deepseek-harness-handbook/blob/main/docs/en/getting-started/headless-agent.md
- dsh + MCP 插件架构：https://news.qiniu.com/archives/1789958634751.md / https://news.qiniu.com/archives/1793325329206.md
- npm 包：https://www.npmjs.com/package/@hyzyn/dsh-plugin-kit（MCP 可视化配置插件，兼容 0.1.7-rc.2 ~ 0.2.1-alpha.1）
- 社区插件目录：https://github.com/hacksing/dsh-plugins（311 插件，含 MCP 类）
