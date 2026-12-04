# T36 桥接交互面完备化——web/手机 = 本地终端完整操控面

**立项**：2026-12-04 用户指令「cc和dsh在web和手机的聊天界面展示方式也适配一下。可以发挥本地全部能力吗，比如说斜杠命令、任务登记、询问用户问题等功能」。
**拍板**（2026-12-04 两问两答）：① 范围=本批 CC + dsh 复用协议（推荐项——协议与组件做成 dsh 可复用，dsh 桥接本体随 T31 拍板开工对齐）② 节奏=登记挂账，等开工指示。
**C4 结论（2026-12-04 实测）**：审批流不依赖 claude-agent-sdk——P0 自建 loop 用 `anthropic`（1.15.0 已装+锁定），全仓库 claude-agent-sdk 零引用；本机凭证+合规端点（DeepSeek anthropic 网关）齐 → auto 模式审批即启用，零安装零阻塞。镜像备份结论：清华 403 不可达，阿里云有包（win_amd64 wheel 至 0.2.99）——若未来真需 claude-agent-sdk 走阿里云。
**状态**：✅ 已落地（2026-12-04）——C1（18c906a）/C2（684f106）/C3（c6aaef0）已落地；C4 结论已定；C5 完成：E2E 15 绿 1 skip、live 审批验证双轮通过（同意→git commit 落地；拒绝→审计「用户拒绝」命令未执行）+ 修复决议类型错配真 bug（`_wait_decision_future` bool→字符串源头映射，回归测试 2 项锁死）。

## Context

**现状盘点（代码实证）**——web/手机聊天界面经 CC 桥接（`agent/claude_bridge.py`，cloud→本机 CC headless 双向流）今天已具备：

| 能力 | 状态 | 证据 |
|------|------|------|
| 对话执行 + 流式 token/思考过程 | ✅ | `_run_query` stream-json 映射 |
| 工具调用观测（ToolCallCard） | ✅ | tool_start/tool_end 事件 → 前端卡 |
| 多轮会话（--resume 续接 + 会话映射落盘） | ✅ | SessionStore |
| 停止生成联动（手机点停止 → 杀本机挂起任务） | ✅ | stop_request |
| 审批卡 UI + decision 回传通道 | ✅ 全链路齐（C4 核实） | ChatPage 367/1277/1872 + api/v1/chat/approvals.py + `_pending_approvals`/decision 回传（claude_bridge.py:200-204/309-325）已有；触发=SDK 模式（auto：有凭证+合规端点），依赖 `anthropic` 包（已装 1.15.0 锁定）——非 claude-agent-sdk（P0 自建 loop 早已替代） |

**三个缺口（用户点名）**：

1. **斜杠命令**：CC headless 模式下 `/xxx` 是普通文本（斜杠是交互终端 UI 层能力），不会展开执行。做法：桥接层自己展开——prompt 以 `/` 开头时查项目 `.claude/commands/*.md` + 用户级 `~/.claude/commands/`（frontmatter + `$ARGUMENTS` 参数替换），展开后喂给 CC；未知命令人话提示可用清单。
2. **任务登记**：TodoWrite 已在白名单（bridge_policy `_BASE_TOOLS`）可用，但任务清单状态没映射成事件 → web/手机看不到 CC 的任务进度。做法：bridge 解析 TodoWrite tool_use input（每次携带完整新清单）→ 新增 todo 事件 → 前端任务清单卡。
3. **询问用户问题**：两条路——
   - **审批**：C4 核实结论——审批流依赖 `anthropic`（已装锁定）而非 claude-agent-sdk（P0 自建 loop 替代）；本机凭证+合规端点齐 → auto 模式审批即启用，live 验证留谷时段。
   - **CC 主动提问**：headless 原生不会问。做法：桥接系统提示加约定「需要用户提供信息/拍板时输出 `【提问】…`」→ bridge 检测 done 文本标记 → question 事件 → 前端问题卡 → 用户回复经既有 resume 续聊带回答继续原任务。不依赖 SDK，一定可做。

## 实施（5 commit）

### C1 协议层：todo/question 事件全链路
- `yuanai_core/core/schemas.py` 新增 `todo_event` / `question_event` 构造器
- WS Hub 中继 + 云端 chat 流 SSE 转发（对齐 approval_event 既有通路）
- 事件形状按 dsh 可复用设计（dsh_bridge 落地零改造映射）

### C2 桥接层：命令展开 + todo 映射 + 提问标记
- 斜杠命令展开：prompt 以 `/` 开头 → 项目+用户级 `.claude/commands/*.md` 查表（`$ARGUMENTS` 替换）→ 展开进 prompt；未知命令 → error_event 人话命令清单
- TodoWrite 解析：assistant tool_use 里 `name=="TodoWrite"` → `todo_event(todos=input.todos)`
- 提问标记：done 文本 `【提问】` 行 → `question_event`；桥接系统提示补提问约定

### C3 前端：任务清单卡 + 问题卡 + 命令浮层
- `TodoListCard`：勾选态/新增任务动画，随事件更新（每轮从事件重建）
- `QuestionCard`：问题展示 + 提示用户回复继续；回复走普通消息通道（resume 续聊）
- 输入框 `/` 前缀命令提示浮层（列可用命令，点选填入；web/手机同渲染）
- 全部走 T33 气泡体系（移动端微信式/桌面豆包式），web/手机同一组件

### C4 审批启用核实（结论：零安装即启用）
- 镜像实测（2026-12-04）：清华 403 拒绝访问；**阿里云 200 有包**（903 链接、147 个 win_amd64 wheel，镜像最新 0.2.99 vs PyPI 官方 0.2.189，滞后属常态）
- **关键核实**：审批流不依赖 claude-agent-sdk——P0 自建 loop（`agent/claude_loop.py` `run_sdk_loop`）用 `anthropic` SDK（venv 已装 1.15.0 + requirements 锁定）；全仓库 claude-agent-sdk 零引用
- 本机实测：`endpoint_compliant()`=True（BASE_URL=api.deepseek.com/anthropic 合规网关）+ 凭证在 → auto 模式（main.py/tray.py 构造处 sdk_mode 缺省 None）审批全通；无凭证用户机自动降级 CLI（无审批，设计如此）
- 审批链测试：test_claude_loop.py 14 项全绿（review 同意/拒绝/超时 deny fail-closed）+ bridge 交互子集 55 项全绿
- 结论：无需安装，审批启用零阻塞；live 审批流验收（真 DeepSeek API：git commit 类命令 → 手机弹审批卡）留谷时段（00:30 定时）

### C5 文档 + 测试 + 全量回归
- 方案状态段、看板 T36 行、docs/features.md（CC 桥接段补交互面能力）、交接单三行
- 测试：bridge 单测（命令展开/标记解析/todo 映射）、前端卡片测试、全量 pytest + tsc/build + E2E
- E2E 新增：todo 卡渲染、问题卡回传继续、命令展开（mock bridge 流）

## 验证

- 全量 pytest 无新增失败；`npm run build` 绿；E2E 全绿
- 手动验收（普通用户路径）：手机/web 上 @claude 对话输入 `/xxx` 命令展开执行；CC 跑多步任务时手机实时看到任务清单卡勾选；CC 输出【提问】→ 手机弹问题卡 → 回复后 CC 继续原任务；SDK 装上后 git commit 类命令手机弹审批卡同意/拒绝

## 不做的事

- **dsh 桥接本体**（随 T31 拍板开工，本批只保证协议与组件可复用）
- CC 原生交互终端级体验（headless 语义内做满；完整交互留在本机 CC 终端）
- 平台计划三件套/待办看板（已通过 MCP + 云端可用，不在本批）
