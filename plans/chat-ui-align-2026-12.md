# T33 聊天框 UI 全面对齐业界（微信交互 + AI 助手体验，2026-12-03 立项）

**状态：✅ 五 commit 全部落地（2026-12-03），等用户部署 + 真机验收**

## 用户定调原文

> 「规划一下网页端和手机端的 ui 吧，网页端适应键盘和鼠标用户的使用习惯，手机端适应触屏用户的使用习惯。还有你能找到现在微信聊天框语音吗，就是单击打字，长按语音转文字，右滑编辑左滑取消，有内容松开发送无内容松开取消。总之优化一下使用，全面一点。还有其他ai现在跟用户交流都不会输出一大段了，而且生成的速度也会减慢。还有ai输出内容都没有气泡的边界而且左右会铺满聊天界面。总之，对齐业界通用聊天框吧，能直接用的直接用不自己研发」

## 用户拍板三项（AskUserQuestion）

| 决策点 | 拍板 |
|---|---|
| 滑动手势 | 微信标准**上滑两档**：上滑一点（60-120px）=转文字进输入框可编辑；滑到顶（>120px）=取消；原地松手=识别后直接发送 |
| 语音形态 | **只做转文字发送**（语音气泡挂账） |
| 头像 | **AI 带头像 + 用户带头像**（微信式） |

## 现状根因（三份探查已核实）

| 用户感知 | 根因 |
|---|---|
| 气泡铺满没边界 | 无头像列；AI 气泡无边框、底色与页面底对比弱；手机端气泡 90%/94% + 消息区 padding 4px 几乎贴边；表格/图表块 width:100% 撑满气泡 |
| 输出一大段/变慢 | 全链路已是逐 token 流式（无服务端聚合），但前端无节奏层（渲染粒度=网络到达粒度+React 合批）；长回答滚动冻结尾部屏外累积成大段；done 前串行追问预测 LLM（最长 12s 假 loading）；模式判定同步 llm.invoke 阻塞首字；@automation 整段 token；直接命令无 token 且前端丢弃 done.display_content（空白缺陷） |
| 无微信式语音 | 录音+ASR 链路完整但封装在 VoiceCall 弹卡内；无按住说话/滑档取消/转文字交互；无 isComposing 保护（中文输入法回车误发送）；全站无 pointer:coarse 检测 |

## 落地记录（5 commit）

### C1 气泡头像化 + 边界强化 + 触屏/键鼠基线（`f7fbf2d`）
- `frontend/src/components/chat/Avatars.tsx` 新建：UserAvatar（头像图回退首字圆）/ AgentAvatar（身份色块+首字）；App.tsx 顶部栏同步复用消除重复
- MessageBubble 微信式横向行（头像列+内容列）；删除用户气泡上方昵称行；exec 执行窗口/委派任务卡保持全宽无头像
- AI 气泡 1px 边框强化边界（不动主题变量）；桌面 max-width 75%→65%；手机端 padding 12px 8px、气泡 90%/94%→85%
- `useTouchDevice` hook（pointer:coarse 优先 + maxTouchPoints 兜底）

### C2 移动端微信式语音输入（`1b02a0d`）
- `useHoldToTalk` hook：从 VoiceCall 纯搬移录音/ASR 链路（encodeWav16k→voiceUtils.ts），状态机 idle/recording/recognizing + 上滑两档分发（send/transcribe/cancel，60/120px 阈值）+ <1s 或 ASR 空文本=取消
- `HoldToTalkOverlay` 浮层：纯展示（pointer-events:none），手势挂「按住 说话」条（pointer capture）；档位高亮+波形 CSS 动画（真实音量 AnalyserNode 挂账）
- InputArea：空输入+触屏 → 发送位变麦克风，单击切「按住 说话」模式条（键盘图标切回）；桌面不加（键鼠习惯=打字）；VoiceCall 弹卡保留并存
- isComposing 保护：中文输入法选词回车不误发（全平台）

### C3 前端流式节奏层（`34a349d`）
- paceRef 节奏队列：token 进缓冲，rAF 40ms tick 按 30 字/秒揭示（首块 ≤8 字立即）；非 token 事件前 paceFlushNow 保流序（事件锚定「最后一条消息」语义）；done 有界尾速 flush（≤120 字立即，否则 ≤3s setTimeout 循环揭示完）；stop/error 立即 flush+reset
- 滚动策略重写：贴底跟随 + 用户主动上滑 >40px 才冻结（upAcc 累计）；滚回 120px 贴底区恢复；跟随 rAF 40ms 限频
- done.display_content 兜底：累积内容缺失时补齐（直接命令不空白）
- finalReasoning 快照/流式朗读 feed 移到节奏揭示时执行（视觉与朗读同步）

### C4 后端流式体验（`a80832e`）
- 追问预测后置：done 前串行调用删除 → 新端点 GET /chat/followups/{session_id}，前端落库后异步拉取挂气泡（旧 SSE suggestions 分支保留一个发布周期兼容）
- 模式判定去阻塞：asyncio.to_thread + CHAT_MODE_ROUTER_TIMEOUT 1.5s 上限
- 意图决策等待收紧：INTENT_AWAIT_TIMEOUT 0.35s，决策缺失本地规则兜底（日志 intent=skipped）
- @automation/@analysis 伪流式切块（句末标点切分+40 字硬切+0.03s 间隔）；直接命令 done 前补 token；had_tools 死变量清理

### C5 文档 + 全量回归（本 commit）
- E2E 新增两用例：按住说话浮层生命周期与取消路径（不依赖 ASR——假麦克风 Edge 下录音数据为空，只走 <1s 与上滑取消两条零 ASR 分支）；直接命令回答不空白（Agent 在线走桥接直接命令链，离线走直连 LLM，两条路径都不许空白）；browser fixture 加假麦克风启动参数
- 本方案文件 + 看板行 + features.md 更新

## 验证

1. ✅ 全量 pytest 无新增失败；前端 build 绿；E2E 12 用例全绿（含 2 新用例）
2. **手动验收（普通用户路径）**：
   - 真机手机（触屏）：按住说话三档（发送/转文字进输入框编辑/取消）、没说话松开=取消、虚拟键盘回车发送、气泡头像+边框、不再铺满
   - 桌面（键鼠）：中文输入法回车不误发、Enter 发送 Shift+Enter 换行、流式像人打字不顿不堆、长回答自动滚到底、追问预测出现在回答完成后、AI 气泡边界清晰
3. 回归重点：VoiceCall 弹卡打一通电话（抽取后行为零变化）、执行窗口 exec 全宽、委派任务卡、停止按钮立即 flush、排队消息 done 后 ≤3s 出队

## 不做的事（挂账）

- 语音气泡（音频消息可播放，需后端音频存储+新消息类型）
- 真实音量波形（AnalyserNode 采样）
- 桌面端按住说话按钮（键鼠习惯打字优先）
- exec 执行窗口气泡化（设计选择保留）
- 移动端回车=换行（保持=发送，AI 产品惯例）
- 服务端人工延迟/分块（前端节奏层已解耦视觉节奏）
