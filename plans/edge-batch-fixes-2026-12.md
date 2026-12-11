# T64 放量后五问题修复批 + 两条立规（2026-12-11 立项）

> 2026-12-11 用户放量后发现五个问题并立两条规：
> 「1. 聊天框有东西没有发送，切换其他对话会跑到其他对话里，刷新和切换页面会直接消失
> 2. CC 没办法对话，显示【响应中断：服务端提前结束（未收到完成信号）】
> 3. 有一些统筹小元有的功能 CC 没有——通用功能直接用同一套代码，特有功能只出现在特定窗口
> 4. 管理系统查看用户对话有乱码，不能直接复用正常对话的代码吗
> 5. 管理系统 IP 目前还是显示 IP，IP 和具体地区都显示比较好吧
> 立规：该做的功能自主做不要等指出；新功能先看现存代码有没有可复用的，不重复造轮子」
>
> **状态：✅ 已落地（2026-12-11 当日，随 T63 之后第二个 commit）**

## 一、五问题根因盘查（全部核实到代码）

### P1 聊天框内容切会话串话/丢失

- 根因：`input`/`images` 是 ChatPage 层共享 state；`openSession`（切会话唯一入口）清队列/审批卡但**不清输入框**——切走后内容留在框里（看起来"跑到其他对话里"），刷新即丢（内存 state 无持久化）。
- **业界对照**：ChatGPT / 豆包 / 微信（草稿箱）= **per-session 草稿**——每个会话独立草稿，切换会话各自恢复、发送成功即清除、刷新不丢（localStorage）。
- 方案：helpers.tsx 加 `loadDraft/saveDraft`（key=`xy-draft-<sid>`，截断 8000 字）；ChatPage 用 `inputOwnerSidRef` 对齐「输入内容所属会话」，切会话存旧恢复新、新建存旧清空、挂载主对话恢复、输入变化防串写（owner 与 currentSid 一致才落盘）；图片附件不跨会话保留（业界惯例：附件只在当前编辑现场有效，dataURL 落 localStorage 会打爆 5MB 配额）——切会话清 images。

### P2 CC 对话「服务端提前结束」

- 根因链（全链路核实）：CC 桥接 SSE 链路（claude-stream → forward_to_agent → `_bridge_sse`）**没有任何心跳帧**；nginx `proxy_read_timeout 300s`（deploy/frontend-nginx.conf 104/171 行）——CC 长思考（deepseek-v4-pro[1m]）静默 >300s 被 nginx 切断 → SSE EOF 无 done 帧 → 前端 api/index.ts 报「响应中断：服务端提前结束」。
- 次要因素：用户本机 Agent 还是老 exe（T61/T62 未打包）——但老客户端走 WS 回退，WS 端点已有 ping（agent/router.py 919 行），链路本身兼容。
- **业界对照**：SSE 心跳=标准做法（OpenAI/Anthropic 流式接口均以注释帧 `: ping` 保活；前端按 `line.startsWith('data: ')` 解析天然跳过注释帧）。
- 方案：`_bridge_sse` 与云端直连 `_relay` 同款心跳——30s 粒度注释帧 `: ping\n\n`；`_bridge_sse` 累计 10 次（300s）无事件才判「Agent 响应超时」（行为与原来 300s 单次 wait 等价）；`_relay` 累计 20 次（10min）判真挂起发错误帧收尾（不让 loading 永久卡住）。前端零改动。

### P3 CC 窗口功能对齐审计（通用共用同一套代码）

审计结论（核实 ChatView/MessageBubble/InputArea 全部条件渲染）：

**架构上已共用**：CC 窗口与主对话共用同一 ChatView + MessageBubble + InputArea，props 完全一致。

| 功能 | 主对话 | CC 窗口(exec) | 拍板 |
|------|--------|---------------|------|
| 复制 / 修改（用户消息）/ 下载聊天记录 / 图片上传 / 停止 / 重试 / 提问卡 / 任务清单卡 / 来源卡 | ✓ | ✓ | 已统一 |
| 朗读 | ✓ | ✗ | **本次统一**（长执行结果朗读有价值） |
| 点赞 / 点踩 | ✓ | ✗ | **本次统一**（执行结果反馈，落库口径与对话相同） |
| 保存图片 / 举报 | ✓ | ✗ | **本次统一**（CC 截图产物应可保存；举报入口通用） |
| 追问预测 / 重新生成 / 继续生成 | ✓ | ✗ | **重新生成/继续生成→T65 二次修正统一**（截断续写走桥接，SessionStore 带上下文）；追问预测保留差异（桥接无预测数据源） |
| 分享 | ✓ | ✗ | **T65 二次修正统一**（2026-12-12 用户纠正「通用功能合并给 CC」——后端三守卫改 `(chat, claude, automation)` 白名单，分享页说话人表已支持 claude/automation 配色） |
| 语音通话 / 按住说话 / 工作娱乐分段 / 任务设置 | ✓ | ✗ | 保留差异（执行窗口=任务下达语义；CC 模型由 Agent 端固定——CC 确实不需要，符合「不需要的不合并」） |
| CC 特有：slash 命令 / 本机执行徽标 / 工作台 / CC 活动徽标 / 任务列表面板 | ✗ | ✓ | 特有保留 |

### P4 后台用户对话乱码

- 根因：消息落库 content 带 `\x00META\x00{json}\x00` 信封前缀（helpers.tsx encodeMsg 写入——信封承载 sender/toolCalls/状态等元数据）；主对话 ChatPage.parseHistory 有剥离层，后台 UserChatsTab 直渲原始 content → `\x00` 控制符 + JSON 串显示为乱码。
- 方案（按用户指示复用正常对话代码）：信封剥离提取为 `helpers.parseStoredEnvelope`，ChatPage 与 UserChatsTab 共用同一函数（单点，不复制）。

### P5 管理系统 IP 只显 IP 无地区

- 根因：ip_region 定位（T52 建的 yuanai_core/pure/ip_region.py）已接入**用户行为分析**（db/session.py query_visit_analytics 已算 location，UserAnalyticsTab 已渲染「大概位置」列）——但**仪表盘登录监控卡**（DashboardTab）只显 `{r.ip}`，后端 admin_dashboard login.recent 不返回 location。
- 方案：后端 dashboard login.recent 补 `location`（同款 ip_region 口径，失败降级 None）；前端 IP 后附地区 `IP（省市）`。

## 二、两条立规落地

- CLAUDE.md 纪律区新增 15/16 条：**该做的功能自主做不等反馈** + **新功能先查现有代码复用不造轮子**
- 长期记忆 feedback-proactive-and-reuse 登记

## 三、实施清单

1. ✅ P2：`_bridge_sse` 30s 心跳（10 次 300s 判超时）+ `_relay` 30s 心跳（20 次判挂起）——SSE 注释帧，前端零改动
2. ✅ P1：helpers 草稿三函数 + ChatPage owner ref 对齐 + openSession/handleNewSession/挂载主对话三处存/恢复
3. ✅ P4：parseStoredEnvelope 提取共享，ChatPage 与 UserChatsTab 双端引用
4. ✅ P5：admin_dashboard login.recent 补 location + DashboardTab 渲染「IP（地区）」
5. ✅ P3：MessageBubble 桌面+移动双端 exec 变体放开朗读/点赞点踩/保存图片/举报（重新生成/继续生成保留窗口差异）
6. ✅ 立规：CLAUDE.md 15/16 + 记忆
7. 验证：后端全量 pytest + 前端 tsc/build
8. 打包 exe：用户本机 Agent 更新（收进 T61/T62 作业队列改动——老 exe 无 job_poller，只能走 WS 回退链；新 exe 走作业队列链路更稳）——随本批交付执行
9. ✅ **T65 二次修正（2026-12-12 用户纠正「通用功能合并给 CC，包含侧边栏、气泡、聊天框；CC 不需要的不要合并」）**：
   - 气泡层：MessageBubble 全部 `!isExec` 条件移除——放开**消息/代码块分享、HTML/SVG 块下载、重新生成、继续生成**（委派卡仍不分享）；保留差异仅三条 CC 真不需要/不可行的：流式同步读（无数据源）、追问预测（桥接无预测数据源）、执行块平铺形态
   - 聊天框/侧边栏：会话分享入口 ChatPage 本就窗口无关（onShare 无条件传）——原被后端 400 拦下，现放行
   - 后端：`api/v1/chat/share.py` 三守卫（会话/消息/代码块分享）`kind != "chat"` → `kind not in ("chat", "claude", "automation")`；测试口径同步更新（`test_session_agent_kind.py` 分享拒绝→放开、`test_message_share.py` 执行窗口消息分享 400→200），37 用例全绿

## 四、验证口径

- 后端全量 pytest 绿（含 chat 桥接/agent jobs/plan 等既有回归）
- 前端 tsc/build 绿
- 人工路径：①主对话打字→切 CC 窗口→切回=内容还在；刷新=内容恢复；发送后清空 ②CC 长任务不断流 ③后台「用户对话」点开无乱码 ④仪表盘登录监控显示「IP（地区）」
