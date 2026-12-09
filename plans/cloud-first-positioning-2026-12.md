# T57 云端为核心 · 本地按需推荐（2026-12-09 用户立项）

> 用户原话：「我看聊天，随便聊天ai回复都附带标注本地离线，跟主推本地一样，云端才是核心啊。等用户的需求必须使用本地智能体的时候再推荐用户安装和使用本地智能体，注意检测用户有没有本地，不要用户有了还给他安装包。」

## 背景与现状核实

| 触点 | 现状（立项时） | 问题 |
|------|--------------|------|
| CC 窗口云端回退提示词 | 强制开场白「本地 Claude Code 离线，我暂为云端应答」+ 结尾引导 | 每轮回复都带本地离线标注 |
| 主对话云端回退提示词 | 首句「当前用户的本地智能体离线，由你在云端直接服务」+ cloud_fallback.md「如实说明当前是云端模式」 | 闲聊也带离线上下文 |
| 安装说明书注入（T56-C6） | wants 关键词含「怎么/如何/一步」宽泛词 | 「小元怎么用」等闲聊命中安装段 |
| 安装说明书注入 | 无 has_local 检测 | 已装用户问安装问题仍收安装包步骤 |
| CC 窗口徽标 | 「Claude Code 离线 · 云端兜底应答」 | 「离线/兜底」贬义标注 |
| 说话人标签 | 「云端兜底」（前端 agents.ts + 后端 share.py/views.py） | 同上 |
| 侧栏 CC 离线悬浮提示 | 恒为「请前往「本地 Agent」页下载安装」 | 已装用户被推安装包 |
| /agent/status | 只返回在线设备 | 前端无法区分「有本地未启动」与「没有本地」 |

## 业界基准

- **豆包/DeepSeek/ChatGPT 网页版**：网页端即主产品，桌面客户端只在「下载 App」按钮/设置入口露出，绝不在对话内容里推销客户端。
- **ChatGPT 移动/桌面推荐**：按触发条件（如访问需客户端能力的功能）提示，用户已装则不重复推荐。
- 结论：对话回复零推销、能力需要时才提客户端、已装不推安装包——本方案按此直接执行。

## 拍板点（全部按用户指令直接执行）

- **D1 提示词去离线化**：云端兜底提示词删掉「本地离线」标注与强制自报；云端即主身份；本地终端只在用户需要本地能力时按需提及。
- **D2 注入窄化 + has_local**：安装段 wants 关键词收窄为（安装/环境/配置）；注入带 user_id 检测绑定设备——已装用户注入「已装提示」替代安装步骤。
- **D3 标注改名**：CC 徽标「离线 · 云端兜底应答」→「云端模式」；说话人「云端兜底」→「云端小元」。
- **D4 侧栏分流**：/agent/status 增加「已绑定但离线」条目（online=false）→ 前端 hasLocalDevice；离线悬浮提示有本地→引导启动、无本地→下载安装。

## 实施（C1-C3 一次提交）

- **C1 后端**：api/v1/chat/router.py——`_OFFLINE_SYSTEM_PROMPT` 重写（云端主身份+按需口径）；新增 `_local_install_note(user_id)`（已装→引导启动/未装→按需一句话引导，异常空串）；CC 回退提示词重写（删强制自报/结尾引导）；`_install_guide_snippet` wants 窄化；`_install_guide_injection(prompt, user_id)` 已装分支；两处调用点传 user_id + 追加 note；api/v1/agent/router.py `_get_agent_status` 追加离线绑定设备条目；api/v1/chat/share.py、yuanai_core/core/views.py 说话人「云端兜底」→「云端小元」；docs/agents/cloud_fallback.md 身份卡重写（去离线/兜底，按需口径）。
- **C2 前端**：config/agents.ts 标签改名；ChatView.tsx 徽标文案；ChatPage.tsx（在线判定带 a.online + hasLocalDevice 状态 + Sidebar 传参）；Sidebar.tsx 悬浮提示分流。
- **C3 测试文档**：test_install_guide.py（窄化负例 + has_local 双分支 + _local_install_note 双分支 4 新用例）；test_entertainment_mode.py（回退提示新口径）；test_views_pure.py / test_session_share.py（「云端小元」标签）；方案状态/看板/交接单。

## 验证

- 后端全量 pytest + 前端 tsc/build。
- 冒烟：无设备用户问「小元怎么用」→ 不注安装段；问「怎么安装本地终端」→ 注安装段；绑定用户问安装 → 注「已装提示」。
- E2E 全量随批次跑。

## 状态

✅ 已落地（2026-12-09 晚，用户立项即实施）。
