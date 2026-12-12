# 当前会话交接单

> 维护纪律（2026-11-22 立规）：**每次 commit 时更新下面三行**——新会话启动/压缩时钩子会自动把本文件注入上下文，无缝接续。压缩前的完整对话另有全量存档（data/session-archive/，gitignore）。

## 当前任务

**云端 CC（云端执行体）立项登记 ✅（2026-12-12 用户立项「整一个相对独立的云端cc，作为云端智能体运行，负责云端代码编写和部署代码的责任，这样是不是要git分支了」+「要承受多用户高并发以及用户角色权限隔离，只有管理员才能管理本项目的开发和部署工作，要好好设计了」+「要独立，在项目重启或出现问题时能独立运行并做出修复，应该用finalshell可以命令行打开吧」）**：方案 `plans/cloud-cc-2026-12.md` 已登记 + 看板 T68 行，**未开工**。双车道架构——车道 A=本项目开发/部署/修复（**仅管理员**：cloud-cc/<任务> 分支→PR→合入；修复闭环探测→诊断→人审→修复→验证→记录；破坏性动作人审留痕）车道 B=多用户沙箱写码（microVM 隔离/配额并发/余额护栏，管理员白名单内测→放量）。**独立部署单元**（compose 外容器 restart=always，主项目挂也不死）+ **SSH CLI 兜底通道**（平台全挂也能用，FinalShell=SSH 客户端，CLI 复用 yuan textual 层）。业界对照 2026：Kata/Firecracker microVM=多租户默认边界（NIST 800-190 共享内核不够格）/ Copilot Workspace 仓库权限继承+agent-scoped secrets+deny>ask>allow / Google SRE「copilot not autopilot」人审+审计。执行序=T38 安全加固前置→车道 A（管理员自用）→车道 B（多租户）。D1-D8 拍板点待用户过目。

**产物全量抽底 + 缩略图形态 + 查看器滚轮/拖拽修复 ✅（2026-12-12 用户连续拍板「是气泡外的底部」「不是迷你条，是缩略图」「放大可鼠标拖动，丝滑一点。现在放大滑动滚轮外面的聊天界面滚动」「先横向排，满了再纵向」「可以，以后除了文字其他产物就这样」「html为啥在原位，我说的全提出来」「还有其他代码块」「html放大滑动滚轮上下不放大缩小了就上下滑动吧」——#61）**：**产物块全量抽到气泡外底部**——MessageBubble contentSegs useMemo：streaming 中返回 null 走纯 MarkdownContent、完成后 splitSpecialBlocks 拆 main/tail（mermaid/SVG/HTML/代码**不分长短**全部归 tail——用户逐轮收紧「全提出来」），tail 渲染在气泡关闭标签后正下方 flex wrap 容器（gap 8 marginTop 6——先横向排满换行）；气泡内只剩正文文字；HTML 块=320×200 顶裁缩略预览（iframe 自然高 420 顶裁 + pointerEvents none 防预览交互 + 底部渐变遮罩「点击查看全貌」）点击开全屏；短代码（≤15 行）全量直显（业界共识短代码折叠过度，不套迷你条）。**缩略图形态**——DiagramBlocks DiagramMiniBar→DiagramThumb：渲染图缩小预览（dthumb-svg 缩放样式 max-height 200/宽 ≤320）+ 底部 30px 渐变遮罩条+放大图标；mermaid/SVG 图块=气泡外缩略图、点击开 SvgZoomViewer 大图（渲染中点击立即开占位符、渲染完成自动替换）；长代码保持迷你条。**查看器滚轮/拖拽/HTML 自然滚动**——ZoomViewport：原生非 passive wheel preventDefault 阻断滚轮穿透聊天列表（★只 preventDefault 不 stopPropagation——合成 wheel 根级委托，原生 stopPropagation 会杀死缩放逻辑，探针实证徽章不出 transform 恒 scale(1)）；拖拽丝滑=拖拽中直写 wrapper transform 不逐帧 setState、松手一次性提交；HTML 全屏查看器改 ZoomViewer plain（去缩放注入脚本）——iframe 内滚轮走内容自然上下滚动（用户拍板「就上下滑动吧」）、遮罩区原生 wheel preventDefault 防滚动穿透聊天列表；代码大视图同 plain（滚动语义）。验证：tsc/build 绿 + Playwright 探针 v9 22 项全绿（块全部在气泡外下方/横向 wrap 同行并排/mermaid 缩略图 168×200/HTML 预览 320×200 气泡外/短代码 json 1 行气泡外/大视图滚轮缩放 140% 徽章且 .chat-main scrollTop 不变/拖拽 translate(125,75)/Esc 关闭/HTML 查看器滚轮无缩放徽章自然滚动/探针会话软删清理）。docs：lessons #76-77 + features.md 本批段。

**重复内容双通道修复 + 图块简略形态 ✅（2026-12-12 用户报「气泡里好像有两次重复——两份相同 mermaid timeline + 结论两遍」+「为啥渲染的还是上面还这么大」+「我之前的要求不是将代码块最后渲染到气泡下面，做成简略图吗」+「之前小元是不是有要求过回答的文字要简短，怎么现在文字还是很多」——#56-#60）**：**重复根因双通道**：①**后端草稿泄漏（通道 A）**——工具调用轮（草稿轮）正文也实时 yield，与最终轮拼接成 [mermaid][mermaid][结论][结论]；三处同口径修复（yuanai_core/core/chat.py `_deepseek_agent_stream` 云端直连主路径 + `stream_agent_events` LangGraph 豆包分支 + agent/orchestrator.py 本地统筹循环）：正文轮内缓冲、轮末定案——带 tool_calls 的轮整体丢弃（assistant content=None 不进模型历史），无工具调用的最终轮才整体下发；新增 test_chat_stream_drafts.py 2 回归测试。②**前端 done 兜底二次入队（通道 B）**——DB 实证「2 + 3 = 5。2 + 3 = 5。」逐字双份=字节级复制：自动朗读+云端主对话的同步路径下，replay/同步模式 token 尚在缓冲（或已喂 TTS）未揭示、lastMsg.content 为空 → done 的 display_content 被二次 paceEnqueue 拼成双份；修复=pace 对象 `hadToken` 标记（token 事件置位、每轮 paceReset 复位）+ done 兜底入队加 `!hadToken` 守卫（只在全程无 token 的流里放行——直接命令才走这里）。**图块简略形态**——#55 代码迷你条同款口径：DiagramBlocks.tsx 共享 DiagramMiniBar（源码 >15 行 mermaid/SVG 图块气泡内一行条「图表 N 行」→ 点击 SvgZoomViewer 全屏大图，渲染后台进行 PNG/SVG 下载照常，≤15 行短图保持直渲），MarkdownContent COLLAPSE_LINES 导出复用。**简洁要求再收紧**——orchestrator.md/cloud_fallback.md 两卡「先结论后要点、默认两三段以内、搜索/工具结果不整段复述」+ _OFFLINE/_ENTERTAINMENT 提示词同款 + 草稿纪律（工具调用前不输出正文草稿）；test_project_overview 断言随口径更新。验证：全量 pytest 1705 绿 2 skip + tsc/build 绿 + Playwright 双探针绿（mermaid 迷你条=1/条高 37px/点击大视图含渲染 SVG/Esc 关闭/无重复短语；自动朗读开「2+3」答案单份）。

**实机反馈修复批 ✅（2026-12-12 用户四连反馈「发两个字怎么显示成两行 / 5 个字显示 5 行大小不一 / 代码块太占地方做缩小版点击放大 / 朗读和生成依旧没同步，生成应该跟着朗读节奏走」——#50-#55）**：①**用户气泡身份行打回**——T65 二次修正上置身份行实机「两字两行」（署名一行+气泡一行）；微信/豆包/ChatGPT 惯例自己的消息不署名（身份行只留给 AI——多智能体需区分说话人），用户行回纯气泡靠右 ②**气泡宽度塌陷修复**——真凶=列容器收缩到气泡 max-content 后 66.67% 百分比循环解析 + overflow-wrap 压到单字→每字一行；列定宽 `width:'100%'` 后短消息仍紧凑、长消息封顶 2/3 ③**操作图标规则**（用户拍板「功能图标只出现在最新消息里」+「AI 生成时先不要显示」）——最新消息完成态常显、历史气泡 hover 显示、生成中不显示；移动端长按菜单不受影响 ④**编辑两步确认**——window.confirm 微信 WebView 经常不弹/静默取消→气泡内武装态（第一点变红+✕+「将清空其后 N 条」，修改内容自动解除武装；其后无消息一步直存）⑤**朗读与生成同步（揭示随播放）**——节奏层只喂不揭示，揭示由每段音频开播回调驱动（noFeed + feed 锚定 msgIdx 防委托换泡串位）；**逐句串行合成**（同刻只一个 synth 在途、完成回调链式切句——完成序=文本序不乱序；句末切割+FORCE_CUT 90 兜底）；收尾延迟到播放完成（onFinishAll 消费 p.finish——落库内容=揭示后全量防刷新丢回复）；停止/关自动朗读=快进补揭示 ⑥**代码块缩小版**——长代码（>15 行）=一行高迷你条（语言+行数+复制/下载/分享/图表化+放大图标，图标 stopPropagation）→ 点击弹 ZoomViewer plain 大视图（92vw/84vh 滚动看全貌，Esc/✕/遮罩关）；短代码保持全量直显；CSV 图表化保留。**验证**：全量 pytest 1704 绿 3 skip + E2E 20 绿 2 skip + tsc/build 绿 + Playwright 探针（气泡/图标/编辑 14 项、代码块 10 项、朗读 v6 时间线 32 句 TTS 句级揭示）全绿；探针期间发现后端跑在系统 python 无限流豁免 + 测试账号当日 50 条配额被探针烧光（429 分诊）→ 已按纪律重启 venv python + RATE_LIMIT_DISABLED=1 + 重置配额 Redis key。文档：features.md 实机反馈修复批段 + lessons #70-73 + 看板 T65 行打回注记。

**T67 升级策略审查与执行 ✅（2026-12-11 用户问「看看功能还有什么可以升级的。框架使用度，之前只扩展了 react 和 fastapi 吧，其他的呢」；2026-12-12 追加「审查完直接执行吧，不要找我确认了」→ 审查+执行当日全链落地）**：全栈使用度盘点表（方案 `plans/upgrade-strategy-2026-12.md`：前端 vite 4→**7.3.8 定版**/TS 5.6→5.9.3/react 18→19.3.1；后端 fastapi 新但契约闲置=Top 7 挂账、SQLAlchemy 2.0 引擎 0 文件 typed 风格=远期、settings.py 862 行手写 0 BaseSettings=下批、langchain/langgraph 破坏性频发=半年一检；**Python 3.10 已 EOL 合规类**）。**批次 A 全落地**：A1 前端工具链（React 19 修复=全局 JSX 命名空间移除 2 处显式导入；**vite 8.4.2 Windows 间歇死亡→降级 7.3.8** + plugin-react 5.2.0；补测 vite 7 dev 在 LLM/SSE 负载下同样死=与 rolldown 无关，lessons #65）；A2 vendor 四组分包（收尾复查发现未落盘→补写+重验 build）；A3 ErrorBoundary 补公开路由段 + 重试改 location.reload；A4 ETag/304（sha1 强校验 + no-cache + 鉴权先行，test_agent_docs 10 绿）；A5 Dockerfile `python:3.12-slim`（**部署由用户执行**）；**A6 E2E 稳定面切换 vite preview**（dev 服务器间歇死亡绕开，`preview.proxy` 独立配置，E2E_BASE 默认 4173）。**顺手修 E2E 三处**：#36 按住条移动端等待口径 / 放量按钮即时 count 改 wait_for / hold_to_talk 共享 context 污染 finally 兜底 + 点按条重试 + 登录卡顿幂等重点（lessons #68）；新教训：后台任务继承主 shell cwd 起 npm 必显式 cd（lessons #69）。验证：tsc -b ✅ build ✅ **E2E preview 三连绿 21P 1S** ✅ 全量 pytest **1704 绿 2 skip** ✅。挂账：vite dev 死亡（7/8 同签名）半年后随 vite 8 复查 / React 19 script-tag 警告排查 / 批次 B（T66 Top 5-9 + eslint 10）/ 批次 C（SQLAlchemy typed 迁移、TS7 观望）。**收尾：已 commit 57501cb / f75fc9b / b0fc87d / 6e7a58e；GitHub 挂账已销账 ✅（2026-12-12 随审查二跑 b83dd0f push 成功，c4002de..b83dd0f 共 7 笔一次性补推：5f1407a/a2b34fd/57501cb/f75fc9b/b0fc87d/6e7a58e/b83dd0f，无挂账）；Gitee 由用户自推；部署由用户执行（前端新构建 + 后端镜像 python:3.12）。** **每周六审查二跑 ✅（2026-12-12，覆盖 T67/#36 增量）**：①重复代码×2（vite server/preview 双份代理合并共享 apiProxy；E2E 输入等待选择器三处合并 `_input_ready_selector(viewport)` 助手）②三绿重验（pytest 1704 绿 3 skip + E2E preview 20 绿 2 skip + tsc/build 双绿）③合规四查过 ④UI 合规（ErrorBoundary/#36 输入文件）；发现存量 `#fff` 硬编码 74 处→挂账 ⑤覆盖盲区：ErrorBoundary 无组件单测→挂账 ⑥补建 docs/acceptance/2026-12-12-upgrade-batch.md；audit-weekly 登记二跑行 + 挂账 ×2。

**#36 手机端输入交互重做 ✅（2026-12-12 用户原始规格「用户点一下是键盘输入，长按是语音输入，侧滑可编辑」——T33-C2 初版「语音模式切换」形态作废）**：**微信式输入模型**——空输入+触屏+键盘未拉起 → 「按住 说话」条常驻（无语音模式切换、发送位不再变麦克风）；点一下=拉起键盘（切 textarea，焦点走挂载后 effect——按住条渲染时 textarea 不在 DOM，直接 focus 会落空）；按住 ≥450ms=语音录音（上滑 60-120px 转文字进输入框并自动拉起键盘 / >120px 取消 / 原地松手识别后直接发送，T33 拍板微信标准）；长按结束后的合成 click 用 holdBarEndedRef 忽略（防松手误拉键盘）。**VoiceCall→useHoldToTalk 合并（审查重复代码 top1）**：录音/ASR/发送唯一实现点=useHoldToTalk（HoldToTalkOptions：zones/minDurationMs/recordingHint），VoiceCall 变纯外壳（zones:false 恒发送、lastText 回显、下滑关闭用 phase==='idle' 守卫）。终态文案外抛提示条 role=status（aria-live，失败可感知+读屏）。验证：tsc/build 绿 + E2E T11 重做 6 段（按住条常驻→点按切键盘→失焦回条→长按浮层→上滑取消+「已取消」提示条断言→快速松手「说话时间太短」提示条断言，触屏 mock 改 cookie 防污染共享 context）+ T8 2 绿。features.md T33-C2 段同步。**交付前复查（用户立规「宁愿多考虑一段时间，也不要半成品」——修 3 缺口 + lessons #63）**：①按住中按住条被 loading 翻转换掉 → 指针事件丢失孤儿录音麦克风常亮（修复=条消失且手势非空闲一律 cancelHold）②兜底桥接 onTranscript 恒 null 会提示「已保存」但啥没存（修复=兜底抛「语音暂不可用」走失败提示，且无桥接不渲染按住条）③E2E 补转文字档（60-120px「松开转文字」）断言，两档全覆盖。验证：tsc/build 绿 + E2E T11/T8 2 绿。**已知限制（非 bug，代码注释已注明）**：iOS 键盘收起不触发 blur 时按住条不自动回显（打字不受影响，textarea 仍在）；真实音量波形/语音气泡挂账不变。**收尾：已 commit 5f1407a；GitHub 推一次失败挂账（errno 10054，范围=5f1407a 一笔，随下次成功推送补推不重试）；Gitee 由用户自推。**

**#35 按住说话全链路修复 ✅（2026-12-12 用户反馈「按住说话的文本连进入对话上下文都不行」排查——useHoldToTalk/VoiceCall/useVoiceCall/InputArea 四处）**：根因三洞：①**孤儿录音**——getUserMedia 首次授权可数秒，松手早于麦克风就绪时 recordingRef 还 false、stopRecording 空转 → 授权回来后录音永不停、麦克风常亮、重按全被守卫挡（修复=pressIntentRef 按下意图：就绪后先查手还在吗，不在即丢弃；hook 与 VoiceCall 弹卡同修）②**失败静默丢弃且不可感知**——全部终态文案（已取消/太短/没录到/识别失败/权限拒绝）只写 idle 态 statusText 而浮层只在非 idle 渲染=用户看到「啥都没发生」；短句误判=时长阈值按按下时刻算、getUserMedia 耗时把短句吃掉（修复=按下即进录音态浮层即时反馈；finish() 终态统一出口经 onIdleStatus 外抛到输入区 flashTip 提示条；时长只算真实录到的音频 recStartRef）③**建会话竞态**——ensureVoiceSession 新建 sid 后 ref 未同步，紧接的「是否当前会话」校验误判已切走 → 只落库不发送（修复=setCurrentSid 后立即同步 sidRef，渲染期镜像提前写同值安全）。验证：tsc/build 绿 + E2E T11 按住说话生命周期 + T8 移动布局 2 绿。lessons #62。下一步=#36 手机输入交互重做（点=键盘/长按=语音/侧滑=编辑，VoiceCall→useHoldToTalk 合并随行）。

**架构三原则立规 ✅（2026-12-12 用户立规「功能服务于架构，架构服务于最终愿景。多智能体不做角色分工只做触及不到的分工，比如云端和本地，其他角色分工只做设定上的切换比如娱乐和工作」→「整理一下，然后继续之后的任务」）**：三原则入 CLAUDE.md 大方向定版段 + 纪律 #18 + 长期记忆 product_positioning（含 MEMORY.md 索引）：①功能服务于架构、架构服务于最终愿景——决策链从愿景出发，功能不得绑架架构；②多智能体只做「触及不到的分工」=云端↔本地（物理不可达），**不再新增角色型智能体**；③其余分工一律做设定切换（娱乐↔工作=同一智能体人格/模式切换）。随后继续 #35/#36 按住说话批次。

**每周全面审查首跑 ✅（2026-12-12 用户定档「以后就定在每周六了」+「先别在bug上加bug了」——六类清单全量执行，结果登记 docs/audit-weekly.md）**：①**重复代码**：三代理报告 11 项按收益排序（top1=VoiceCall↔useHoldToTalk 合并入 #36 批次）；已处置：删死代码 ModelSelector.tsx（零引用）+ agent/audit/（T42 退役零引用）+ agent/tools/selenium_tools/（退役空壳）+ [htalk-debug] 日志三处 + @volcengine/rtc 死依赖（package.json+lock 同步）；TableChart 复查为活代码（MarkdownContent lazy 引用）不删。②**Bug**：全量 pytest 1698 绿（3 fail 2 error 单跑全绿=测试隔离 Redis max-5-sessions 互踢，挂账）；配对 17 绿（新增一次性消费回归锁 ×2）；jobs/pairing/job_poller 43 绿；tsc+build 绿；E2E 全量 19 绿 1 偶发红 2 skip（todo_card 全量偶发、单跑 17.55s 绿——挂账口径=E2E 偶发红单跑复验）。③**合规**：【高】pair_code 永久保留→一次性消费+绑定窗口爆破计数（api/v1/agent/pairing.py + test_agent_pairing.py 回归锁）；wss 护栏下沉 `_http_base`/AgentJobClient 构造（托盘自动覆盖，agent/pairing.py + agent/job_poller.py）；LIKE 通配转义（api/v1/admin/chats.py）；/auth/cost 走 get_user_balance 单点（api/v1/auth/router.py）；文档漂移 13 处（orchestrator.md 委派清单去 automation 系统提示词污染 / automation.md·claude_code.md 入口描述 / CLAUDE.md T22 白名单补 acceptance+project-overview / README jobs·pairing·Tab 22 个·ws:// / architecture.md 统筹模型 deepseek-flash+工具数 61+20+目录 / features.md 工具数 / backend-conventions ws://+Agent 开关 / ModelsTab 退役标签）；NUL 字节 14 处转义（MarkdownContent 恢复文本 diff）。④**UI**：AI 松散修复（容器禁 pre-wrap + p/li 作用域恢复）DOM 实测 31px→4px；Mascot SMIL `animate=isLast` + reduced-motion 一票否决（Mascot.tsx/Avatars.tsx/MessageBubble）；用户气泡 E2E 几何回归锁。⑤**覆盖盲区**：E2E 两偶发红修复（todo_card 锚 `.todo-card` 类、user_bubble_align 发消息竞速先等行上屏）。⑥**文档**：lessons.md 新增 #56-61 六条教训；audit-weekly.md 执行记录+挂账表。**收尾：已 commit 3dba735；GitHub 推一次失败挂账（errno 10054 不重试，随下次成功推送补推——范围 128363d..3dba735 三笔：cb0a8b2 T65 二次修正 + eff710c 交接单 + 3dba735 本批）；Gitee 由用户自推；微信推送+总结表本会话末执行。**

**T65 二次修正批 ✅（2026-12-12 用户纠正「我之前说过用户气泡最大覆盖三分之二吧，用户头像和名字在气泡上面。还有介绍合并小元的通用功能给 cc，比如会话分享啥的，包含侧边栏、气泡、聊天框的通用功能合并。cc 不需要的不要合并」——两处执行偏差修复）**：①**用户气泡身份行上置**——T65 落地把用户头像做成微信式气泡右侧且无名字，用户原话「头像和名字在气泡上面」未落实 → MessageBubble 用户行改列式、气泡上方身份行（UserAvatar 26px + display_name/username 12px 600）与 AI 身份行同构，66.67% 上限不变；Playwright 双视口探针（桌面 1280/移动 390）验证几何上置+名字渲染+右缘对齐全过。②**CC 窗口通用功能合并**——原只对齐了气泡操作按钮（T64 P3），分享/重新生成/继续生成仍被 `!isExec` 挡 → 气泡层全部 `!isExec` 移除（消息/代码块分享、HTML/SVG 下载、重新生成、继续生成；截断续写走桥接 SessionStore 带上下文）；侧边栏会话分享入口本就窗口无关；后端 `share.py` 三守卫（会话/消息/代码块）`kind != "chat"` → `("chat", "claude", "automation")` 白名单（分享页说话人表已有 claude #d97757 / automation #e65100 配色）；保留差异仅三条 CC 真不需要/不可行的（流式同步读、追问预测无数据源、执行块平铺形态）。测试口径同步：test_session_agent_kind 分享拒绝→放开、test_message_share 执行窗口消息分享 400→200。验证：share 相关 37 用例全绿 + tsc/build 绿。文档：T65 方案新增第五节二次修正 + T64 方案 P3 对照表更新 + features.md T65 段 + lessons #55（用户原话逐词拆断言）。**收尾：已 commit cb0a8b2；GitHub 推一次失败挂账（errno 10054 不重试，随下次成功推送补推）；Gitee 由用户自推；微信推送+总结表本会话末执行。**

**T63 验收工作流修复立项 + 交付工作流定版 ✅（2026-12-11 用户四问「这版本验收是怎样的？为啥部署了管理员也是老版的？验收成功后验收文档应该显示已验收；不同版本验收文档写在一起不方便；负责验收的管理员应该先体验到部署后的能力吧」+「开发完成做测试，部署完成再来个测试，之后管理员确认没问题了再由他最终拍板。整理一下较为完整的工作流吧」+「部署是定期攒批的，不会一次任务就部署一次」）**：**立项登记+实施全链**——方案 `plans/acceptance-workflow-2026-12.md`（C1-C6）+ 看板 T63 行，用户已拍板「go 全按推荐」谷时开工当日全链落地 ✅：C1 cookie 补全+续期（email-login 补设 + auth 中间件 admin 响应统一续期，共享助手 set_fe_cookie）/ C2 顶栏「验收预览」徽章 / C3 验收文档分版本（docs/acceptance/ 五批次+README、Dockerfile tag 自动绑 version.json、acceptance/list 端点防穿越+状态动态算、AcceptanceTab 批次列表+状态徽章——放量后自动变已验收）/ C5 scripts/deploy_smoke.py 生产冒烟（管理员 cookie 分流回归锁，零 LLM）——验证 test_release 6 绿 + test_agent_docs 10 绿 + 全量 pytest 1688 绿 3 skip + tsc/build 绿；C4 打包随本批交付收尾。**「管理员也是老版」根因查实**：①邮箱验证码登录不设 xy_fe cookie（只有密码登录 role==admin 分支设，R1' 以来邮箱是主推登录方式）②cookie max_age=86400 仅登录一刻设一次从不续期（token 长期有效 cookie 已过期）。**工作流文档定版**——新建 `docs/workflow.md` 全链 11 环节（①立项→②开发→③测试关卡一本地三绿→④收尾五件套→⑤推送分工→⑥打包→⑦攒批定期部署→⑧测试关卡二部署冒烟→⑨测试关卡三管理员人工验收→⑩最终拍板放量→⑪交付微信推送+总结表）+ 回滚通道双通道 + **攒批部署口径**（定期统一部署，一次覆盖自上次放量以来全部已交付批次，冒烟/验收/放量各一次）；CLAUDE.md 文档指针表加行。**GitHub push 挂账（d1c3a39/fe3c5cd/a63dbb6 三笔：errno 10054 / 连接超时，只试一次不重试，随下次成功推送一并补推）；Gitee 由用户自推。**（2026-12-11 收尾：挂账三笔实际 hash 已核实为 d1c3a39/fe3c5cd/a63dbb6；本批 commit 随推 GitHub 超时失败——push 2 分钟超时远程仍在 9d42b06，挂账=9d42b06..HEAD 全部（d1c3a39/fe3c5cd/a63dbb6 + 本批）待下次成功推送一并补推，不重试）

**T64 放量后五问题修复批 + 两条立规 ✅（2026-12-11 用户放量后反馈五问题 + 立规「该做的功能自主做」「新功能先查复用不造轮子」）**：见看板 T64 行 + 方案 `plans/edge-batch-fixes-2026-12.md`。五问题根因全部核实到代码并修复：①聊天框草稿 per-session（ChatPage 共享 state → localStorage key 含 sid，切会话存旧恢复新/发送清除/刷新恢复，图片附件不跨会话）②CC「响应中断」= nginx 300s 空闲超时 × SSE 零心跳 → `_bridge_sse`/`_relay` 30s 注释帧心跳（SSE 标准保活，前端零改动，10 次=原 300s 口径）③CC 窗口通用功能对齐（ChatView/MessageBubble/InputArea 已共用 → exec 变体放开朗读/点赞点踩/保存图片/举报；追问/分享/语音/分段器保留窗口差异，对照表入方案；**2026-12-12 用户纠正「通用功能合并给 CC」→ 分享/重新生成/继续生成/HTML-SVG 下载放开 + 后端分享白名单，见顶部 T65 二次修正行**）④后台用户对话乱码 = `\x00META\x00` 信封前缀 → helpers.parseStoredEnvelope 两端共用 ⑤IP 补地区（dashboard login.recent 补 location）。两条立规入 CLAUDE.md 纪律 15/16 + 长期记忆。

**T65 聊天气泡双端界面优化 + 生命感动效 ✅（2026-12-11 用户三连反馈「手机端聊天界面没一起改 / 头像不要用首字好丑 / 加动效有生命感」）**：见看板 T65 行 + 方案 `plans/chat-bubble-ui-2026-12.md`。业界对照拍板 D1-D7：①AI 头像上置身份行双端同构（豆包删头像差评反证）②头像=小元吉祥物渐变球（Mascot.tsx 抽 MascotIcon，orchestrator/local/cloud_fallback 三身份同形象，其余智能体保留首字圆）③宽度差异化 AI max 100% / 用户 max 66.67%（用户点名 2/3）④动效四件（球自带呼吸/生成中光环脉冲+色点跳动/气泡入场 fade-up 仅最新一条/思考三点，reduced-motion 全关）⑤exec/委派不动。**验证抓出真 bug 修复**：用户行旧 DOM `[内列,头像]`+row-reverse 翻转后头像渲染在气泡左侧（DOM 断言实测 x=123 < 气泡 x=236）→ 头像统一首子项，移动端 201 行全绿。验证：E2E T17 绿 + Playwright DOM 双视口断言全绿（maxWidth/头像几何/吉祥物 svg/动效类名/流式光环）+ 全量 1688 绿 2 skip + tsc/build 绿。

**T66 框架能力补强 Top 1-4 已落地 ✅（2026-12-11 用户问「fastapi 和 react 等框架的能力有没有完全发挥」→ Explore 全仓审计 + 用户拍板「先做见效快一批」）**：见看板 T66 行 + 方案 `plans/framework-abilities-2026-12.md`。审计结论：没有完全发挥且短板不均——FastAPI 流式/实时/长任务/文件重能力发挥好，闲置「声明式契约与工程化」（Depends/response_model/Pydantic Settings/统一异常/orjson）；React 加载与离线用好，闲置长列表渲染/数据请求层/并发特性/Web Worker/组件测试/分包。拍板范围=Top 1-4，Top 5-10 挂账；「未用但合理」8 项不做；多 worker/Web Worker 暂不碰。**谷时开工当日全链落地**：①异步去阻塞（中间件/限流同步 IO 包 asyncio.to_thread + 认证态 Redis 缓存 authstate:{uid} 60s 四处主动失效 + 连接池 pre_ping/recycle/timeout）②ChatView 渲染减负（key 改 msg_id + useStableCallback 8 回调稳定化 + 流式揭示 startTransition）③orjson（自研 ORJSONFastResponse——FastAPI 0.136 官方类已弃用）④统一异常体 {code, detail, request_id} 四来源 + request_id 中间件 + 前端 422 对齐。验证：后端全量 1701 绿 3 skip + E2E 18 绿 1 flaky（单跑绿，并发下 AI 回复时序）+ tsc/build 绿。另立规 17（2026-12-11 用户「记住，写到规范里」）：管理员长令牌传递约定——桌面 token.txt 读取、用完立即清空，令牌不进仓库/文档/记忆（CLAUDE.md 纪律 17 + 长期记忆）。

**分享页三反馈 + 截断排查批次已落地 ✅（2026-12-11 用户分享链接反馈「网络搜索后回答加数字编号且不是上标、朗读还读这个数字；最底部来源网站再折叠；排查消息截断」+「谷的时候再执行」——零 API 消耗的编码/阅读/测试即时做，真实 LLM 验证留谷时）**：**#6 引用上标**——前端 MarkdownContent citeTransform（`[N]`→`cite:N` 内链，fence+行内代码掩码防误转、lookbehind `(?<![\w])` 防 arr[1] 误转）+ `a` 组件拦截 cite: 渲染 sup（0.7em accent 色），MessageBubble 按 search_web 工具调用门槛传 citeMode（wiki「回调存在才启用」门槛模式复用）；分享页 share.py 同门槛同口径（`_has_web_sources` 查 META + `_cite_links_core` core rule 配对改写 link_open/link_close tag=sup + 页面壳 CSS `.bubble sup.cite`）。**#7 朗读剥编号**——toSpeechText 整段路径 stripMarkdown 后剥 `[N]`；useStreamingRead 流式路径 stripCiteFeed 跨 feed carry 状态机（防 `[1` 被 token 拆开，stop/finish 复位）。**#8 来源折叠**——SourcesBlock 默认折叠成一行「来源 · N 个网站」按钮 + 旋转 chevron + aria-expanded，展开才渲染全部（去掉前 4 条限制）。**#9 截断排查（Explore 全链路报告）**——保存/读取/渲染/分享四层确认无截断（TextDecoder stream 多字节安全、save 无 slice、get_chats 无切片）；三处代码修复：①DeepSeek 原始通道 create 补 `max_tokens`（B4 修复只在 get_llm 生效，主路径走原始通道重建 AsyncOpenAI 参数被丢弃绕过、被网关 4096 硬切——最可疑根因）②归档表 0046 content 改 MEDIUMTEXT + db/session.py AIChatArchive 同改（TEXT 64KB 上限会击穿，与热表 0026 口径一致；本地 dev DB 已 ALTER）③job_poller 末批 flush 有界重试（连接失败重排队后 3 次补发，仍失败标 failed「流式回传失败」失败可感知——此前无人补发致尾部事件含 done 丢失）。验证：后端全量 1684 绿 3 skip + 分享三件 31 绿 + job_poller 19 绿（含 2 新回归）+ 前端 tsc/build 绿。docs：lessons #49「修复落错路径」（修 LLM 参数先画通道图）+ features.md 联网搜索条目补三改。**留谷时验证**：①谷时长回答复现看 chat.py 诊断日志 finish_reason 不再 length 硬切 ②微信内置浏览器真机 ③豆包分支 max_tokens 实测（怕 8192 低于 Ark 默认反而减容量）④前端 replay 重放期间刷新不落库缺陷（ChatPage 时序，修复候选未动手）⑤nginx 300s 空闲超时（服务器配置，随部署清单）。

**T61 云边连接 v2 + T62 高并发预案已全部落地 ✅（2026-12-10 谷时统一开工，2026-12-11 早收尾）**：**T61**——C1 作业队列（agent_jobs/agent_job_events 表迁移 0045 + jobs.py 四端点 poll 45s/claim/stream/result + 清扫器 10min 超时重排 3 次/7 天保留）；C2 本地取活客户端 job_poller.py（认领即继续轮询并发执行、流式攒批回传、连接异常重排队防丢、jitter 退避）+ ws 回退通道；C3 设备码配对全链（后端 pairing.py 5 端点 init 行复用轮换码/poll 五态/confirm 消费/unbind 作废/devices 清单 + 本地 agent/pairing.py + CLI 横幅 + tray 配对卡 + /device 页面 + AgentPage 设备列表/解绑；CLI 全链路 E2E 真机验证：配对码→模拟网站确认→bound 落盘→设备上线）；C4 双协议并存分流（老 WS 端点原样保留、pending 队列单一事实源迁 jobs.py、按在线状态分流）。**T62**——阶段 0 六项全完成：①预案文档 ②长连接无状态化（随 T61 作业落库）③优雅停机 close 1001 + 客户端 jitter 退避（后端重启 20s 内设备自动恢复实测）④消息表归档（迁移 0046 冷表 ai_chat_archive + scripts/archive_messages.py 默认演练 --apply 才动 + 读路径热冷合并 + /health 大表预警）⑤监控告警兜底（/health 扩展 DB 连通/行数/积压 60s 缓存）⑥LLM key 池接口预留（lc.py get_provider_keys + KeyRotator）。**2026-12-11 早收尾揪出测试残留 + planet 导入线程 GBK 崩雷**：①T61-C3 删除 panel `/api/reinstall`/tray `_inputbox_ps`/`_reinstall_flow` 旧链路后，test_panel.py 与 test_tray_reinstall.py 旧用例未同步（404/AttributeError + pytest 失败渲染 PosixPath INTERNALERROR）——已重写为配对链路 5 用例（pair 状态直出/pair-restart 触发/auth 拒绝兜底→_start_pairing/配对成功换身份重启/失败标 error）。②E2E T51 连挂根因=planet 导入线程 `print("⚠️ …")` 在 Windows GBK 控制台 UnicodeEncodeError → 线程崩 → job 永远 running → 409 守卫永久锁死后续导入（T61/T62 无关，环境旧雷被 E2E 复现）——修复：store.py 三处 print 改 logger + run_import 全局兜底异常必标 failed；残留 job 1184 已清理；lessons #48。验证：后端全量 1682 绿 2 skip + planet 回归 22 绿 + 前端 tsc/build 绿 + E2E 全量 20 绿 1 skip。方案 `plans/cloud-local-connection-v2-2026-12.md` + `plans/scalability-transition-2026-12.md`，看板 T61/T62 行。**挂账**：老客户端兼容期 1-2 个版本；监控告警实际配置挂账于 launch checklist；阶段 1-3 按证据触发。

**T59 生成笔记闭环已落地 ✅（2026-12-10 用户立项「生成笔记，是要用户说生成笔记的时候再生成笔记，也可以在某一次对话中建议用户生成。代码渲染的 HTML 和 SVG 之类的图片可以当做笔记吗？笔记可根据用户的要求进行修改」+「go」拍板 D1-D4 全按推荐）**：C1/C4 三工具 `yuanai_core/tools/note_tools.py`（get_note_content=L0 / create_note=L1 / update_note=L1）落云端工具链 + gate/_registry 登记 + 前端 ToolCallCard 专用结果卡（已保存/已更新/已读取+字数+跳星球页）；C2 气泡下轻提示「要不要存成笔记？」（拍板 D2——T6-P1 输入区上方 chip 迁至最后气泡正下方，轮询 4s×8 替代单次 6s 查询，新发送/切会话即灭）；C3 富内容=html/svg/mermaid 围栏块原样带入（T32 直渲零新代码）；顺带修复 planet_tool get_db 缺导入（2026-11-21 起知识星球检索静默 NameError，回归测试锁）。验证：test_note_tools.py 9 项 + candidates/registry/gate 套件 38 绿 + tsc/build 绿。全量 pytest 1630 绿 4 skip ✅（含 T59+T60 回归）；E2E 19 绿 2 skip ✅（2026-12-10 午休空闲档 126s）。 挂账：候选→导图节点晋升/过期清理（T50 P1）。
**T60 语音双源已落地 ✅（2026-12-10 用户立项「豆包语音还有残留吗？可以在 DeepSeek 语音的基础上把豆包语音再加上。AI 可以自主切换音色。AI 也可以自主切到小元或者是 CC」+「go」拍板 D1-D3 全按推荐）**：C1 双源注册表 `yuanai_core/pure/voice_providers.py`（DeepSeek 2 + 豆包 12 音色，parse_speaker 前缀分流/裸名自愈/未知回退）+ /voice/tts 重构 `_tts_response` 逐请求路由（豆包凭据缺失自动回退 tide）+ `_DEFAULT_AGENT_VOICE_MAP` 恢复 e4a1b69 六角色五音色差异化（小元=少年梓辛/分析=小鹤/采集=开朗弟弟/自动化=清新女生/CC=阳光青年）+ 修 reload_voice_config 默认漂移（zh_female_xiaohe→tide）；C2 后台 ModelsTab「Agent 音色分配」卡（14 音色分组下拉 + 试听按钮，/voice/preview 与朗读同帧协议、前端 `_voiceStream` 复用零重复；GET options 单一事实源/PUT 注册表校验替代 stella/tide 白名单）；C3a 文本对话自主切 CC 链核实已存在（N3 auto 桥接→意图 delegate_claude/delegate_all→CC 委派工具→`_tool_sender` sender=claude 气泡/音色随 CC）+ 回归锁 4 项 + 默认音色表差异化锁 1 项。验证：test_voice_providers 14 项 + orchestrator_intent 新增 4 项 + P0 音色扩双源 48 绿 + tsc/build 绿。全量 pytest 1630 绿 4 skip ✅；E2E 19 绿 2 skip ✅（随 T59 批次一并执行）。GitHub push 挂账已销账（919db77 首推 10054 失败，随 E2E 收尾补推成功至 cfd9634）；Gitee 由用户自推。 挂账：C3b 语音通话切后端（语音流桥接大工程）/ D2b 用户指令切音色。
**每周全面审查（2026-12-09 用户立规「每周进行依次全面审查排查重复、bug跟合规情况」）**：清单=docs/audit-weekly.md 六类（重复代码 / bug 三绿+挂账扫尾 / 合规四查 / UI 自检 / 覆盖盲区 / 文档一致性），每周一次、结果登记执行记录表。本周基础项已随 T56/T57/T58 批次完成（全量 pytest 1607 绿 3 skip + E2E 19 绿 2 skip + tsc/build 绿），完整清单自下周起逐项执行。
**T58 工具执行时长渲染已落地 ✅（2026-12-09 晚用户「go」拍板——「能折叠的折叠显示执行中执行时间」+「整个流程丝滑吗」排查结论：气泡形态已对齐业界，缺口=执行时长不可见）**：前端侧计时零后端改动——tool_start 挂 startedAt、tool_end 结算 duration（秒 1 位小数）并剥离、encodeMsg 落库前统一剥离；ToolCallCard 执行中每秒实时计时（Manus 同款）+ done/error 单步时长（<60s 秒制/≥60s 分秒）；MessageBubble 折叠头「· 总用时 Xs」（some 门控，历史消息文案不变）；主对话与 CC 窗口共用组件同时生效。方案 plans/tool-duration-2026-12.md + 看板 T58 行。**候选待拍板**：CC 窗口文字即时化（exec 窗口同走 8 字/秒+拿全后重放，业界终端=即时输出）。**GitHub push 挂账已销账（2026-12-10 随 T59/T60 批次一并补推成功，afa3959→fc6386c）；Gitee 由用户自推。**
**消息操作按钮悬浮气泡遮挡 + CC 桥 UTF-8 乱码修复已落地 ✅（2026-12-09，任务 #41）**：①气泡遮挡根因=`.yuan-tip` CSS 伪元素气泡被聊天滚动容器 overflow 裁剪（顶部边缘/部分滚出视口时气泡不可见——「每次出都有遮挡」），MessageBubble 14 处 + DiagramBlocks 6 处全量换 Portal Tooltip（createPortal→body + fixed 定位 zIndex 9900 永不裁剪，Tooltip 加 wrapStyle prop 承接 chip 的 flex 定位）；探针 12 实测部分滚出按钮气泡完整可见。②乱码根因=claude_bridge stdout 字节块边界切断多字节 UTF-8，errors="replace" 直解在中文处插 �——改增量解码器跨块续解+按行缓冲（单元验证旧路径乱码、新路径完好）。③E2E C8 三次偶发红修复——无历史气泡 skip 不 fail；手机端长按目标改最早已完成气泡句柄（桌面视口先取句柄，移动视口 .msg-actions 条件不渲染无法再定位），不再等「停止生成」消失（峰时慢 LLM/长回复重放超 120s 偶发红）。验证：探针 12 + 乱码单测 + 全量 pytest 1584 绿 2 skip + tsc/build 绿 + E2E 全量 19 绿 2 skip（109.6s）。
**T57 云端为核心·本地按需推荐已全部落地 ✅（2026-12-09 晚用户立项「随便聊天ai回复都附带标注本地离线，跟主推本地一样，云端才是核心啊。等用户的需求必须使用本地智能体的时候再推荐用户安装和使用本地智能体，注意检测用户有没有本地，不要用户有了还给他安装包」）**：C1 提示词去离线化（CC 回退强制开场白「本地 Claude Code 离线，我暂为云端应答」删除 + _OFFLINE_SYSTEM_PROMPT/cloud_fallback.md 去离线标注，云端即主身份、本地能力按需才提）；C2 安装注入窄化（wants 关键词去掉 怎么/如何/一步 等宽泛词 + has_local 检测：已绑设备→不推安装包，`_local_install_note` 按绑定状态注入口径）；C3 前端标注收敛（CC 徽标「离线 · 云端兜底应答」→「云端模式」、说话人「云端兜底」→「云端小元」、侧栏悬浮提示按有没有本地分流 + /agent/status 补离线绑定设备条目）。方案 plans/cloud-first-positioning-2026-12.md + 看板 T57 行。
**T56 CC 安装使用工作流 + 项目工作台已全部落地 ✅（2026-12-09 晚，C1-C7 单 commit，方案 plans/cc-workflow-workspace-2026-12.md + 看板 T56 行 + 验收清单 K/L）**：C1 迁移 0044（projects 表 + chat_session.project_id，inspect 幂等）；C2 /agent/projects 三端点（HTTP 冒烟全绿：401/400/幂等 duplicate/离线人话/403/404/归档 400/503/502/用户隔离）；C3 本机 projects_root + ensure_project 幂等（guard 三件套+CLAUDE.md 模板+git init，evil 名拒绝）；C4 桥接按项目 cwd（端到端真实验证：云端解析→WS→机器 ensure→spawn，首帧 cwd=项目文件夹 is_git:true）；C5 前端项目 chip/下拉/新建弹窗/会话按项目过滤（tsc/build 绿）；C6 一步安装说明书重写 + 云端检索式注入（锚点截段+mtime 缓存，命中/未命中冒烟双向验证）；C7 测试 47 项新增（projects_api 18/cc_workspace 17/bridge_cwd 6/install_guide 6）+ 全量回归 1578 绿 + E2E 20 绿 1 skip（首轮 3 偶发超时=环境负载，重跑两连全绿）+ 文档五件套。**挂账**：本地 CC 会话回传（D4）/ 项目级检索索引 / 多设备路径漂移治理 / 项目改名（文件夹迁移）。
**后台管理五件套已全部落地 ✅（2026-12-09 用户一批次提五项诉求 + 当日拍板 + 当日完工，方案 plans/admin-ops-2026-12.md + 看板 T52-T55 四行）**：**T52 用户分析**——ip2region 离线定位（`yuanai_core/pure/ip_region.py`，省市粒度，游客同定位）+ 后台「用户分析」按用户（含游客）PV 明细排行 + 用户管理角色 Tab（全部/管理员/普通用户/未注册游客，游客标注「未注册」）。**T53 反馈通道**——侧栏底部「问题反馈」入口（与回收站沉底并列，用户中途拍板位置改沉底）→ feedback 会话（agentKind='feedback' 复用主对话管道，云端流式）；后台「用户对话」页分类筛选（全部/普通对话/反馈/违规）+ 聊天窗看全文 + 回复（用户端侧栏实时可见）。**T54 内容安全**——AC 自动机预筛（pyahocorasick，内置分级词库 + data/moderation_keywords.txt 扩展）→ 落库端每条新用户消息扫描 → 自动工单（source=auto_mod，message_id 幂等去重）→ 分级冻结（低=仅通知 / 中=1天 / 高=3天 / 极高=7天封顶，到期自动解冻，管理员可手动解冻/加重）→ 后台「举报工单」红点（30s 轮询）+ 管理员终审（误报关单+解冻 / 冻结覆盖 / 「审核标准」按钮实时渲染 docs/moderation-standards.md）；flash LLM 复核 + 内容安全 API 双预留（默认关=零 LLM 消耗）。**T55 下载开放**——T39（602f673）前后端同守整体撤销：自服务取码/版本清单/带码下载全链对登录用户开放；下载页默认版本优先 + 历史版本折叠（复用 2026-11-28 既有形态）；敏感端点（截屏）仍由登录+设备绑定守卫；普通用户本机 Agent 无需 LLM key（执行体走云端模型层，T5 云端代理备查）。
**T51 笔记编辑器升级——CM6 换芯已落地 ✅（2026-12-08 用户拍板「万兴可以不用，我现在就不怎么用了，我担心的就是本项目现在的能力，写笔记的体验会很初级」→「go」）**：调研四路线定版 CM6 + @uiw/react-codemirror（方案 plans/note-editor-upgrade-2026-12.md：业界对照表 + 拍板点 D1-D5 按业界推荐直接执行，AI 辅助写作挂账）。C1-C6 全部落地：C1 依赖（npmmirror）→ C2 NoteEditor 换芯（装饰渲染+工具栏+预览保留）→ C3 [[wiki]] 补全 → C4 图片粘贴（compressImage 单点）→ C5 移动端 → C6 测试文档。四连环坑修复（from 语义/extensions 引用/basicSetup 常量/斜体正则）记方案 T19 调试实录 + lessons #38。**峰谷纪律（用户立规「注意峰谷时段」）**：白日零 API 消耗（编码+单测+tsc/build），E2E 全量（c8 真实 LLM）18:35 空闲时段执行——现行官方峰谷价（2026-08-17 起）：高峰=工作日 9:00-12:00、14:00-18:00，**其余全部时间空闲半价**；旧「00:30-08:30 夜间错峰」已于 2025-09-05 取消。验证：T19 单条绿 + 前端 tsc/build 绿 + **E2E 全量 20 绿 1 skip（92s）**。
**T50 知识星球大融合增量调研登记（2026-12-08 按用户 2026-12-04 新方向「先研究成熟产品」开工，12:00 后批次）**：基线衔接 docs/knowledge-planet-vision-2026-11.md（三条核心原则「分层不合表/AI 写回提案制/文件为王+云边协同」不动，P0/P1/P2 部分/P3 已落地——P1 候选区=T6-P1 ✅，2026-11-21；候选→导图节点晋升挂账）。本次增量调研五产品（Obsidian/Notion/语雀/Mem.ai/Reflect）+ AI Memory 赛道 → 共识 8 条（vibe notetaking 成共识 / AI-first×text-first 分化、可编辑 wiki 层大厂空白 / 自动关联须可解释 / 认知外包=沉淀展示「为什么」/ 隐私成卖点 / MCP 把 vault 变 Agent 记忆中枢 / 小记式捕获入口 / 自动组织须连删除合并去重）→ P1 候选区设计细化（对话一键沉淀/「记住这个」→ 星球 inbox → 摘要+来源+建议归属+关联理由 → 采纳升笔记/拒绝软删/批量合并）。拍板点 D1 开工范围 / D2 与 T26 关系 / D3 采纳自动存记忆 / D4 检索统一口径，待用户拍板立项。方案 plans/knowledge-fusion-2026-12.md + 看板 T50 行。零代码改动（docs-only）。
**T48 账号切换已全部落地 ✅（2026-12-08 用户立项「加个可切换账号的功能，记得调研一下成熟方案，以后做功能不要让我再说了」+「做完沉淀经验」）**：调研→方案→实施→验证→沉淀全链完成，1 commit。方案 plans/account-switching-2026-12.md（业界基准对照表：Google/Discord/淘宝/Telegram/安全共识 → 拍板点 P1-P4 全按推荐）。实现：api/index.ts 存储层（savedAccounts 上限 5/upsert/remove/refresh/switchAccount）+ AuthContext 集成（login 记住=upsert、logout 先 remove=退出即从本机移除、bootstrap/refresh 同步展示字段）+ AccountSwitcher 顶栏下拉（当前账号进用户页/其他账号免密切换/添加账号/退出登录，index.css .account-menu-item）+ App.tsx 顶栏头像 Link 替换 + LoginPage（已存账号选择器+「使用其他账号」分割线+/login?add=1 模式跳过重定向+提示文案）。验证：E2E T18（独立 context：添加账号→admin 登录激活→免密切回→顶栏昵称随切换变化+两账号俱在+savedAccounts 两行；首跑失败=当前账号断言口径错，lesson #37）+ 全量 E2E 19 绿 1 skip（70s）+ tsc/build 绿。沉淀：features.md T48 段 / lessons.md #37 / README 功能段 / 方案状态✅ / 看板 T48 行✅ / 本交接单。
**手机提醒已打通 ✅（2026-12-08 用户问「任务完成后把消息发手机提醒我，怎么提醒」→「可以」→ 当日给 SendKey）**：Server酱 微信推送全链路验证通过（scripts/notify_phone.py 读 data/phone_notify.json 的 sendkey——已填用户 SendKey，data/ 已 gitignore 不入库；标题 32 字节/内容 4000 截断，未配置给引导、失败退出码非 0 不阻塞）。**每批完工自动推微信**。②平台原生 Web Push 仍需立项排期。
**T47 三次反馈「气泡位置设置失效」修复 ✅（2026-12-07 同日，用户「靠左靠右没用啊，现在还是靠左，点了也不改。你每次写完做测试吗，自动化测试呢」）**：根因=位置对齐写在内层列 alignItems——外层列 `alignItems: flex-start` 把内列收缩到恰好气泡宽（T47 v2「短气泡不拉横幅」的收缩机制）后，内层 `flex-end` 在自宽容器里是空操作，靠左/靠右两个设置渲染一模一样（纸面推演全对、实机一测即穿，lesson #36）。修复=对齐改到外层列（`isUser ? flex-end : flex-start`，头像行式移动端不受影响）。**测试口径回答（用户问责）**：每批确有单元 1485 + E2E + tsc/build，但原 17 条 E2E 全是行为断言、无一条位置断言——布局类回归从此批起配坐标锁：新增 E2E T17（发唯一问句「2+3 等于几」→ 气泡 boundingBox 中心与视口中线比较，靠右/切靠左/切回三态自包含）。验证：T17 单条 21.9s 绿 + 全量 E2E 18 绿 1 skip（首轮 c8 被峰时真实 LLM 生成拖超 120s 偶发失败，单跑 7.9s 绿 + 全量重跑 68s 18 绿，后端日志无错误——环境波动非回归）+ tsc/build 绿。
**T47 二次反馈四连修全部落地 ✅（2026-12-07 同日，用户四诉求「自动朗读没办法中断，他跟气泡的朗读按钮不是同步的吗」「现在它好像又开始读代码了，是全部文字读完再读的代码，而且现在中断不了了」「用户气泡靠右吧，改到设置里吧，默认靠右」「之前不是说朗读的速度与文字生成的速度一致吗，能够做到吗」）**：④**朗读与按钮双向镜像**——useStreamingRead 模块级活跃态+订阅（气泡朗读按钮镜像「打断朗读」点击即断流式读；气泡开整段朗读先断流式读；尾读自然播完 finishingRef+maybeComplete 自动复位活跃态，此前 reading 恒 true 不收敛）；⑤**朗读漏代码根因修复**——真凶=toSpeechText 管线顺序：行内代码替换先于 stripCodeFences，把围栏符成对吃掉（````→``、```→`），四反引号块/围栏内嵌 ` ```python` 示例行/未闭合围栏全失效、代码漏进朗读——重排「先剥围栏再剥行内」+ 新增缩进代码行剥离（≥4 空格/tab 无围栏代码块，整段 stripIndentedCode 逐行过滤+流式缩进状态机）+ 围栏正则补 CRLF 容忍（`[ \t]*\r?` + `\r\n` 成对吞噬，否则 \r\n 围栏误判未闭合文末文字全丢）；⑥**同速门控**——pendingChars 积压计数（缓冲+在途合成+队列，合成失败/打断/播完即时扣减 fail-open），ChatPage 三揭示路径（replay/stream/尾速 flush）统一门控积压 >30 字暂停揭示等 TTS 消费（围栏即时揭示分支在前=代码不喂 TTS 无需等；acc/elapsed 归零防攒步长爆发）；⑦**气泡布局设置卡**——靠右（默认）/靠左 分段按钮（localStorage chatBubbleAlign + 事件即时同步，双端生效）。验证：剥代码管线 25 项 sanity（新顺序四反引号/未闭合/示例行+CRLF 围栏+缩进代码整段与流式双路径）+ 单元 1485 绿 3 skip + E2E 17 绿 1 skip + 前端 tsc/build 绿。方案 plans/pace-tts-width-2026-12.md 二次反馈章节 + 看板 T47 行。
**T47 节奏围栏感知 + 朗读剥代码 + 气泡全宽全部落地 ✅（2026-12-07 用户三诉求「写代码时不用减慢，现在写代码块时也会减慢，一轮对话浪费很长时间，只需要文字减慢」「朗读现在会读代码，朗读代码一点意义没有」「聊天气泡横向没有占满…用户的聊天气泡横向更是窄到没边了」+「还有啥没考虑到，一并修了」）**：①**代码块即时揭示**——helpers.tsx 导出 FENCE_OPEN_RE/FENCE_CLOSE_RE 共用围栏口径（围栏符 ≥3；闭合行=只有围栏符与空白，代码里的 ` ```python` 示例行不算闭合），ChatPage 节奏层 replay/stream/尾速 flush 三条揭示路径统一走 paceFenceReveal：围栏内或围栏开头时开围栏行+代码+闭合行**整块即时出现**，出围栏恢复阅读速度；文字步长切到围栏起点为止（防步长把围栏符切成两半导致围栏永不再被识别）；②**朗读静默跳过代码**——流式 useStreamingRead 剥围栏跨 feed 状态机（围栏符可能被 token 拆开，尾部 ≤2 疑似符扣 carry 等下一段拼接再判；stop/finish 复位防上轮未闭合围栏吞下轮开头文字）+ 整段朗读 toSpeechText 围栏块整体剔除（含 ~~~/未闭合到文末/行内代码），口语占位「这里有一段代码」一并删除（用户拍板=连占位都不读）；③**气泡宽度自适应**——65%/85% 上限废除，列随内容收窄（用户右/AI 左）：短消息紧凑、长消息自然撑满 720 消息列与输入框同宽（业界微信/ChatGPT 口径；同日用户追加「太短的也不要全铺」——stretch 全铺第一版被二次打回，改自适应定稿）；④顺带修 T36 口径缺口（注释承诺朗读走 cleanContent、代码里却读原始 content——已改）。验证：围栏状态机 35 项逻辑 sanity（拆分围栏符/示例行非闭合/未闭合/纯代码一次揭示/行内代码不误伤/多块穿插）+ 前端 tsc/build 绿 + E2E 17 绿 1 skip。方案 plans/pace-tts-width-2026-12.md + 看板 T47 行。
**T46 异步韧性修复批次全部落地 ✅（2026-12-07 用户四诉求「切换页面时 AI 也应异步生成 / HTML 放大点叉应直接回对话 / 自由复制没有复制功能 / 处理异步与高并发」）**：①**生成与 SSE 中继解耦**（router.py 云端直连分支）——生成跑在 StreamingResponse 生成器里是丢对话根因（整页刷新杀在途 fetch → uvicorn 取消任务 → 本轮整体丢失），改独立 asyncio 后台任务 + Queue 缓冲，断开只死中继生成跑完；done 帧送达握手 + 5s 未送达**断连兜底落库** `_persist_orphan_turn`（确定性 msg_id "s"/"a"+sha1(session|turn|prompt)[:16] 幂等 + 尾部指纹守卫 + savepoint 唯一索引兜底 + turn 全局显式计算）——用户回来刷新即见；②**SPA 导航加固**：8 处整页刷新导航（AgentPage 关系图节点/统筹/billing/两处说明书、UserPage 充值、MemoryPage 设置、CandidatePanel、ChatPage 工作记忆、NotFoundPage 返回）全改 `<Link>`/`useNavigate`；③**HTML 查看器堆叠修复**：InlineHtmlFrame 校验 `e.source === 本块 contentWindow`（window message 是广播，此前任一块放大消息让所有块弹查看器）；④**自由复制补复制**：选区跟踪 + 「复制所选」chip（copyText + 1.5s 已复制反馈）+ 补 assistant 气泡缺失的结束 chip；⑤E2E 导航定位全量 a[href] 锚定（公告条动态文案吞裸 text= 定位 → T5 卡死 T6/T17 级联失败，教训 #23 补记）。验证：test_orphan_save.py 5 项绿 + 后端全量 1502 绿 3 skip + E2E 17 绿 1 skip + 前端 tsc/build 绿。方案 plans/async-resilience-2026-12.md + 看板 T46 行。
**T45 知识线总纲定版（2026-12-06 用户「我的想法就是这样串成一条线——元素 → 化学 → 生化 → 细胞 → 生态」）**：五环节定位与工程量评估已登记——元素/生态=两端已立项（T43/T44）；化学=化合物库+反应可视化（数据驱动，小）；生化=代谢通路图+动力学 ODE（中）；细胞=**教学级**细胞模拟（中，最大最后做；「接近真实」不碰——2026 调研：Karr 2012 最简细菌=900 篇文献+多年，人类细胞参数可测仅 30-40%，AI 路线需 1 亿+ 细胞数据，科学问题非工程问题）。平台积木全复用：对话入口 + recharts + script_* 管线 + T44 模拟器套路。执行序：先两端 → 化学 → 生化 → 细胞。方案 plans/knowledge-line-2026-12.md + 看板 T45 行。零代码改动。
**T43 元素周期表 + T44 生态模型模拟双专题立项登记（2026-12-06 用户立项「给项目开启两个大的专题，一个是元素周期表，一个是生态模型模拟。现在通用的就两个图一个是地图一个就是化学元素周期表。现在地图软件已经有了，为啥元素软件没有应用呢」）**：T43 方案已答用户之问——地图软件化=「服务」（导航/POI/交易闭环），周期表没成应用=「只是知识」（静态数据印刷品已最优）；2026 新变量=对话式跨元素推理 + 新能源材料时代 + 平台现成积木（recharts/script_* 管线），定位「周期表 × 对话 × 数据分析」知识地图。T44 业界核实=NetLogo 桌面软件 Web 端空白 + 模拟→数据→分析割裂，定位「对话式科学实验」（对话发起→云端受控模拟→动画+时序+相图→落数据集分析），T39 硬约束下执行=云端受控端点。拍板点 D1-D4 待用户拍板开工。方案 plans/periodic-table-2026-12.md + plans/ecosystem-simulation-2026-12.md + 看板 T43/T44 行。零代码改动。
**T37 全部落地（2026-12-04 18:00 统一开工，C1-C8 八 commit + C7 文档收尾）**：① CC 窗口显示+调整本地工作目录（cwd_event/set_cwd，web/手机同渲染）✅ ② CC 写代码需 git 时自行建库（git init 现状已放行，补提示词约定+白名单显式化）③ 小元简洁硬性风格 + 展示速度=人的阅读速度（30→可配默认 8 字/秒）+ **拿全后缓冲重放**（用户拍板）+ 朗读同步（节奏层 v2）④ 项目说明书注入主对话（docs/agents/project-overview.md，问「能干什么」可答）⑤ 知识星球 wiki 化（[[wiki-links]] 渲染+创建提示+自由笔记面板+反向链接面板）✅ ⑥ **T34-B 桌面打磨五项并入 C6** ✅（用户拍板逐项结论：底色加深走主题变量/色点保留/深色走查/exec 保持/停止按钮位）。用户已定：wiki/提示词/说明书形态由 AI 定（回答=两者都要：说明书单事实源 + 提示词约定）。挂账全局规划：本批 → 自动化下线 → T34-A P0 → T31 拍板 → 打包/语音/沉淀层/生产验收。方案 plans/yuan-cc-experience-2026-12.md + chat-ui-align C7 拍板行 + 看板 T37/T34 行。**T38 云边安全加固已登记挂账（2026-12-04 用户问安全问题记入；个人自用阶段不动，商业化前开工）**：方案 plans/cloud-edge-security-2026-12.md + 看板 T38 行。**T39 本地 Agent 能力对普通用户不开放已落地（2026-12-04 用户立项「本地agent相关的就不提供给普通用户了」+「和其他所有待办统一六点后执行」）**：普通用户=纯云端对话（隐藏侧栏本地清单/下载引导/CC 环境面板 + 端点按角色守卫），管理员零变化；方案 plans/local-agent-scope-2026-12.md + 看板 T39 行，18:00 与 T37 同批开工——**同日完成：1 commit 前后端同守（has_local_access 信号单点 + my-code/download-exe 403 + downloads 空清单 + 前端 fail-open 显隐），验证 1417 绿 3 skip + build 绿 + E2E 17 绿 1 skip**。同日立规「对齐行业通用 UI」已固化：方案 UI 立规段（C1=Cursor 式 cwd 条 / C4=TTS 倍速惯例 / C5=Obsidian 惯例 / C6=豆包·ChatGPT·DeepSeek 三基准表；交付前过 UI 六条 + 业界基准对照）+ 长期记忆。**同日追加立项/指令：C8 气泡操作图标收敛（「图标有点多了，保留5个常用的，多余的折叠」：10 图标 → 5 平铺 + ⋯ 三点子面板，双端同构）入本批实施；T40 双端功能一致性（「做界面时两个端尽量一致，只是操作方式略有不同；移动端功能可做简化，要不要做需要评估」）挂账——立规入方案 UI 立规表 + plans/end-consistency-2026-12.md + 看板 T40 行；已核实用户名修改 web 端实际存在（顶栏头像/昵称 → /chat/user 用户页），疑入口不明显。**
**T41 屏幕监控卡 + T42 自动化重构全部落地（2026-12-05 用户「go」拍板，全部按方案推荐选项执行）**：T41 1 commit（本机 WS 截屏通道 + 云端端点 + AgentPage 直播式截屏卡）；T42 四 commit（C1 底座换芯 / C2 结构化感知三件套 / C3 打包收敛 / C4 测试+真机）+ 自动化用户面下线（A 保能力位：前端入口清零/历史窗口只读/@automation 410/委派工具移除，spiderlx 与 MCP run_automation 保留）1 commit + 文档收尾。方案 plans/agent-screen-monitor-2026-12.md + plans/automation-playwright-refactor-2026-12.md + 看板 T41/T42 行。
**用户定调（2026-12-03）「PC 就只是终端……本地智能体按此方向前进，先开个好头。接下来就做界面业界对齐和终端智能体了」→ 两条工作线开工：T34-B 桌面打磨 + T35 终端智能体。T35 已拍板（四问四答全按推荐：CC 优先/托盘独立菜单项「Claude Code 环境」/demo 吸收后不再单独发/模型 deepseek-v4-pro[1m]+v4-flash 可改；桌面打磨五项全做；自动化 A 下线保能力位）——P0 面板「Claude Code 环境」页 + P1 托盘菜单合并智能路由 + 图标单击直达终端（托盘左键=default 项 / 桌面「小元AI Agent」图标 --open-terminal 直进终端）已落地；下一步自动化下线 → T34-B 打磨**。
**T36 桥接交互面完备化已全部落地（2026-12-04 用户指令「先做到云端远程能用本地，
小元统筹先放放」→ 主线直通道，统筹相关挂账不动）**：用户立项「cc和dsh在web和手机
的聊天界面展示方式也适配一下。可以发挥本地全部能力吗，比如说斜杠命令、任务登记、
询问用户问题」。C1 协议层（18c906a）+ C2 桥接交互层（684f106）+ C3 前端卡片与
命令浮层（c6aaef0）+ C4 审批核实（零安装即启用）+ C5 完成——E2E 15 绿 1 skip +
live 审批验证双轮通过（真 Agent+真 DeepSeek：同意→git commit 落地、拒绝→审计
「用户拒绝」命令未执行）+ 修复决议类型错配真 bug（`_wait_decision_future` bool→
字符串源头映射 + 回归测试 2 项锁死）。dsh 桥接本体随 T31 拍板开工时复用本批协议
与组件。
方案 plans/bridge-interaction-2026-12.md + 看板 T36 行 + 任务 #48-#52。
**T33 聊天框 UI 对齐业界（2026-12-03 用户立项，六 commit）+ T34 双调研设计**：
用户定调「网页端适应键鼠/手机端适应触屏；微信聊天框语音（单击打字/长按
语音转文字/上滑取消/有内容松开发送）；AI 别输出一大段、生成速度放缓；
气泡有边界不铺满；能用现成的直接用」。拍板：上滑两档=微信标准（60-120px
转文字/ >120px 取消/原地松手发送）、语音=只做转文字发送、AI+用户都带
头像（移动端）。C1 气泡头像化+边界强化+触屏键鼠基线（f7fbf2d）+ C2
微信式按住说话（1b02a0d）+ C3 流式节奏层（34a349d）+ C4 后端流式体验
（a80832e）+ C5 文档+全量回归（4089937）+ C6 桌面端去手机化（用户截图
验收否决桌面头像/边框/色条——微信式仅移动端 ≤768，桌面回归豆包/ChatGPT
形态；Playwright 双视口 dump 验证 + E2E 12 绿）——本 commit。
**T34 双调研设计（2026-12-03 用户立项「网站版本和本地 Agent 需要对应吗、
耦合高吗；更新失败打不开怎么回事；先仔细设计」）**：A=版本对应与更新
机制——调研+生产诊断闭环（用户本机日志两失败实证 + 19:51 exe 已替换
v20261128 但新进程未起 + 20:32 手动拉起健康连云端；首页下载链 34MB 旧包
orphan）+ 设计提案 P0 三修/P1 三治，方案 plans/agent-version-update-
2026-12.md；B=桌面 UI 设计提案 C7 段入 chat-ui-align 方案（现状与业界
基准同构，打磨点五项）。两案待用户拍板后开工。
T32 候选笔记人话化已全部落地（e8d5001/4d46a6c/90c3609 三 commit，1269
全绿+E2E+build）。位图生图/视频形态挂账演进；P3-11 经验沉淀层本体仍挂账。
GitHub 已补推；Gitee 由用户自推。
T30 P2-10 云端统筹核心化已全部落地（C1-C5 五 commit）；直发层留 10b 增量。
T31 DeepSeek Harness 已登记（plans/dsh-harness-2026-12.md + 看板 T31
行）待用户拍板开工。
分享批次（07b37c6）+ 红点修复（b013388）仍待用户自测推拉建；生产修复
批次等用户重启 exe Agent 验证后走管理员验收 18 项 → 放量。
用户定调「频率太高+全是 md 符号+要以人看得懂的形式体现（文字→图片→
视频，markdown 可以但要渲染，最好有图，也可以用 html）」——C1 后端
（e8d5001：提示词重写轻量 markdown + 按内容配 1-2 张图（表格/mermaid
白名单/html）+ 同会话 pending 防重 + 每日上限 5→2/阈值 8 条 1600 字/
skip 宁缺毋滥）+ C2 前端（4d46a6c：新建 DiagramBlocks.tsx 提取
MermaidBlock/SvgBlock/InlineHtmlFrame + DiagramMdContent 统一分段渲染，
候选区/星球笔记/编辑器三处复用）+ C3 文档+全量回归（1269 全绿 + E2E
+ build）。位图生图/视频形态挂账演进；P3-11 任务经验沉淀层本体仍挂账。
GitHub 已补推（7feb008..90c3609 共 13 commit 一次性成功）；Gitee 由用户
自推。
T30 P2-10 云端统筹核心化已全部落地（C1-C5 五 commit，1267 全绿+E2E 10
绿+build 绿）；直发层留 10b 增量。
T31 DeepSeek Harness 已登记（plans/dsh-harness-2026-12.md + 看板 T31
行）待用户拍板开工。
分享批次（07b37c6）+ 红点修复（b013388）仍待用户自测推拉建；生产修复
批次等用户重启 exe Agent 验证后走管理员验收 18 项 → 放量。

## 最近改动

- **云端 CC 立项方案 + 看板登记（2026-12-12，本 commit，docs-only）**：新建 plans/cloud-cc-2026-12.md（定位三原则对齐/业界对照三表：沙箱隔离·权限模型·自愈运维 Agent/双车道架构图/独立性设计含 SSH CLI 兜底通道/权限矩阵 RBAC/高并发复用 T61-T62/安全 T38 前置/D1-D8 拍板点/执行序四步）+ 看板 T68 登记行；无功能代码。

- **产物全量抽底 + HTML 缩略预览 + 查看器滚轮修复（2026-12-12，本 commit）**：改动清单——frontend/src/components/chat/MessageBubble.tsx（contentSegs useMemo 拆 main/tail：streaming 中 null 走纯 MarkdownContent、完成后 splitSpecialBlocks 把 mermaid/SVG/HTML/代码**不分长短**全部归 tail——用户逐轮收紧「html为啥在原位」「还有其他代码块」；气泡外 flex wrap 块区 gap 8 marginTop 6 先横向排满换行；气泡内只剩正文文字；renderSeg 复用）；frontend/src/components/chat/DiagramBlocks.tsx（DiagramMiniBar→DiagramThumb 缩略图：dthumb-svg 缩放渲染 max-height 200/宽 ≤320 + 底部渐变遮罩条 + 渲染中/语法错误占位；MermaidBlock/SvgBlock 可折叠分支换缩略图；SvgZoomViewer 空态占位——渲染中点击立即开大图；InlineHtmlFrame 新增 thumb 形态——320×200 顶裁预览 iframe 自然高 420 + pointerEvents none 防预览交互 + 底部渐变遮罩，点击开全屏；HtmlViewer 重写——去缩放注入脚本改 ZoomViewer plain，iframe 内滚轮自然上下滚动）；frontend/src/components/chat/ZoomableImage.tsx（ZoomViewport：原生非 passive wheel preventDefault 阻断滚轮穿透聊天列表 + 拖拽直写 wrapper transform 丝滑/松手一次性提交；ZoomViewer 新增 plain 模式——shellRef 原生非 passive wheel preventDefault 防遮罩区滚动穿透聊天列表 + Esc 关闭由外壳处理）；docs/features.md（本批段）+ docs/lessons.md（#76 合成 wheel 拦不住祖先滚动容器——原生非 passive preventDefault、禁 stopPropagation 防杀根级委托；#77 拖拽命令式 DOM 直写+松手提交）。验证：tsc/build 绿 + Playwright 探针 v9 22 项全绿（气泡外下方/横向 wrap 同行并排/缩略图 168×200/HTML 预览 320×200 气泡外/短代码 json 1 行气泡外/滚轮缩放 140% 不穿透/拖拽生效/HTML 查看器滚轮无缩放徽章/Esc 关闭）。

- **重复内容双通道修复 + 图块简略形态（2026-12-12，本 commit）**：改动清单——yuanai_core/core/chat.py（`_deepseek_agent_stream` + `stream_agent_events` LangGraph 分支：工具轮草稿缓冲丢弃、最终轮整体下发）+ agent/orchestrator.py（本地统筹循环同款修复）+ frontend/src/components/ChatPage.tsx（pace 对象 `hadToken` 标记 + done display_content 兜底入队加 `!hadToken` 守卫——自动朗读同步路径 token 在缓冲时兜底内容二次入队拼双份）+ frontend/src/components/chat/DiagramBlocks.tsx（DiagramMiniBar 共享组件——>15 行 mermaid/SVG 图块气泡内一行条，点击 SvgZoomViewer 全屏大图）+ frontend/src/components/MarkdownContent.tsx（COLLAPSE_LINES 导出）+ api/v1/chat/router.py（_OFFLINE/_ENTERTAINMENT 提示词简洁收紧+草稿纪律）+ docs/agents/orchestrator.md + cloud_fallback.md（简洁硬性风格再收紧）+ docs/features.md（本批段落）+ docs/lessons.md（#74-75）+ test/test_chat_stream_drafts.py（新建 2 回归）+ test/test_project_overview.py（断言随口径）。验证：全量 pytest 1705 绿 2 skip + tsc/build 绿 + Playwright 双探针绿（mermaid 迷你条/大视图/无重复 + 自动朗读单份答案）。

- **实机反馈修复批（2026-12-12，d332c11）**：用户四连反馈（两字两行/5 字 5 行/代码块太占地方/朗读生成不同步）。改动清单——frontend/src/components/chat/MessageBubble.tsx（用户身份行撤销回纯气泡靠右；列定宽 `width:'100%'` 修百分比 66.67% 在 fit-content 父容器上循环解析致宽度塌陷每字一行；`actionsVisible = !isStreaming && (isLast || hovered)` 操作图标规则 + hovered state；编辑两步确认 confirmArmed——第一点武装（danger 色+✕+「将清空其后 N 条」）、修改内容解除武装、其后无消息一步直存）；frontend/src/components/ChatPage.tsx + hooks/useStreamingRead.ts（揭示随播放——节奏层只喂 TTS、揭示由 onSegmentPlay 首段提前+逐段音频开播回调驱动、noFeed+msgIdx 锚定防串位；逐句串行合成 synthingRef 门控+句末切割+FORCE_CUT 90 兜底+完成回调链式切句；onFinishAll 延迟最终化落库=揭示后全量防刷新丢回复；停止/关自动朗读=快进补揭示）；frontend/src/components/MarkdownContent.tsx + chat/ZoomableImage.tsx + icons.tsx（代码块缩小版——>15 行长代码迷你条一行高[语言+行数+复制/下载/分享/图表化+放大，图标 stopPropagation]→点击 ZoomViewer plain 大视图 92vw/84vh 滚动看全貌；短代码全量直显；CSV 图表化保留）；docs/features.md（实机反馈修复批段六项）、docs/lessons.md（#70-73）、plans/todo-2026-11.md（T65 行打回注记）。验证：全量 pytest 1704 绿 3 skip + E2E preview 20 绿 2 skip + tsc/build 绿 + Playwright 探针（气泡/图标/编辑 14 项、代码块 10 项、朗读 v6 时间线句级揭示）全绿。附带服务纪律恢复：后端重启为 venv python + RATE_LIMIT_DISABLED=1 + 重置探针烧光的测试账号当日消息配额 Redis key。

- **每周六审查二跑（2026-12-12，本 commit）**：见「当前任务」T67 行末二跑记录。改动清单——frontend/vite.config.ts（server/preview 双份代理合并共享 `apiProxy` 常量）；test/e2e/test_e2e_ui.py（`_input_ready_selector(viewport)` 助手合并登录/切号/用例三处输入等待选择器）；新建 docs/acceptance/2026-12-12-upgrade-batch.md（T67+#36 验收清单：部署要点 + M 表 5 项 + N 表常规回归 6 项 + 开发者验证附注）；docs/audit-weekly.md（执行记录表二跑行 + 挂账表新增 2 项）。验证：全量 pytest 1704 绿 3 skip + E2E preview 20 绿 2 skip + 前端 tsc/build 双绿（四组 vendor chunk 产出确认）。
- **T66-2 startTransition 竞态回退修复（2026-12-12，本 commit）**：用户实机反馈「用户气泡没了」——根因=流式揭示的 `startTransition(() => setMessages(next))` 是整体快照替换，transition 排队期间用户发消息（紧急更新先 commit），pending transition 空闲 commit 时用不含用户气泡的旧快照覆盖 state（React 官方语义：transition 只适合派生状态，lessons #54）。修复=回退该处为同步 setMessages（与 T66 前一致），渲染减负收益由 msg_id key + useStableCallback（memo 生效）承担；删除 startTransition import。验证：tsc + build 绿 + Playwright 探针实测（登录→发独特消息→用户气泡行存在/rgb(37,99,235) accent 背景/右缘贴消息列/文字完整 4 断言全过）。方案文件执行记录 + lessons #54 同步。
- **T66 框架能力补强 Top 1-4 全链落地（2026-12-11，本 commit）**：见「当前任务」T66 行。改动清单——api/v1/middleware.py（认证中间件同步查库/限流三档同步 Redis/并发会话校验 → asyncio.to_thread；新增认证态缓存 authstate:{uid} tv/frozen/exists TTL 60s + invalidate_auth_state 主动失效四处；新增 request_id_middleware 最外层 + X-Request-Id 响应头）；db/session.py（连接池 +pool_pre_ping/pool_recycle=1800/pool_timeout=10）；api/v1/auth/router.py（改密后 invalidate_auth_state）+ api/v1/admin/users.py（吊销/冻结解冻/管理员重置三处主动失效）；api/v1/exceptions.py（统一异常体四来源 {code, detail, request_id} + 422 errors 字段级明细 + 兜底 500 人话不泄露）；api/main.py（自研 ORJSONFastResponse——FastAPI 0.136 官方 ORJSONResponse 已弃用，orjson Decimal→float + default=str 兜底；四 handler 注册；CORS expose X-Request-Id）；frontend/src/components/ChatPage.tsx（8 回调 useStableCallback 稳定化——修 memo 击穿 + 流式揭示首块同步秒出后续 startTransition）+ chat/ChatView.tsx（消息 key 改 msg_id——插入/删除/编辑不再全量重挂载）+ 新建 hooks/useStableCallback.ts（渲染期 ref 快照 + 空依赖 useCallback）+ api/index.ts（422 优先 errors[0].msg）；测试 test/test_token_revoke.py 改走真实 admin 端点（缓存失效全链路）+ 新建 test/test_unified_errors.py 6 用例；文档 plans/framework-abilities-2026-12.md 第七节执行记录 + 看板 T66 行 + docs/backend-conventions.md 两节（统一异常体/异步纪律）+ docs/lessons.md #51-53。验证：后端全量 1701 绿 3 skip + E2E 18 绿 1 flaky（单跑绿）+ 前端 tsc/build 绿。
- **版本备注 mojibake 修复 + 历史数据清洗脚本（2026-12-11，本 commit）**：用户指出 v20261128 备注整条乱码（GBK 字节被 latin-1 误读）——根因在 Windows bash → Python argv 层（requests/FastAPI 链路无辜，v20261211 内联脚本备注正常即证）。改动清单——scripts/build_agent.py（+_fix_mojibake：latin-1 回字节再 GBK 解码+CJK 判定，version/note 入口统一过）+ 新建 scripts/fix_version_notes.py（修生产 versions.json 历史乱码，--apply 才写回、--path 测试用、stdout UTF-8 重配）+ docs/lessons.md #50 + 本交接单。测试：test/test_build_agent.py 7 绿（正常中文/ASCII/emoji 不误伤 + 乱码样本还原）。**部署后跑一次 `docker compose exec backend python scripts/fix_version_notes.py --apply` 修 v20261128 历史备注（versions.json 读文件即生效无需重启）。**
- **T64 放量后五问题修复批 + T65 聊天气泡双端优化（2026-12-11，同批两 commit，T63 后接续）**：见「当前任务」T64/T65 行。**T64 改动清单**——api/v1/chat/router.py（CC 桥 `_bridge_sse`/`_relay` 30s 注释帧心跳：nginx 300s 空闲超时 × SSE 零心跳「响应中断」根治，SSE 标准保活前端零改动）；frontend/src/components/ChatPage.tsx（聊天框草稿 per-session：localStorage key 含 sid，切会话存旧恢复新/发送清除/刷新恢复，图片附件不跨会话）；frontend/src/components/chat/helpers.tsx（parseStoredEnvelope 单点解析 `\x00META\x00` 信封前缀——后台用户对话乱码根治）+ admin/UserChatsTab.tsx + admin/DashboardTab.tsx（IP+地区并显）+ chat/MessageBubble.tsx（exec 操作行放开朗读/点赞点踩/保存图片/举报，T64-3 hunk 随 T65 commit）；CLAUDE.md 纪律 15/16 两条立规 + plans/edge-batch-fixes-2026-12.md 新建。**T65 改动清单**——frontend/src/components/Mascot.tsx（抽 MascotIcon，useId 防渐变 id 冲突）+ chat/Avatars.tsx（小元三身份换吉祥物渐变球 + thinking 光环）+ chat/MessageBubble.tsx（移动端 AI 头像上置身份行双端同构、AI max 100% vs 用户 66.67%、**修复真 bug：用户头像统一首子项——旧 DOM `[内列,头像]`+row-reverse 翻转后头像渲染在气泡左侧，DOM 断言实测 x=123 < 气泡 x=236**）+ index.css（bubbleIn/thinkPulse/avatarGlow 三 keyframes + reduced-motion 全关）+ plans/chat-bubble-ui-2026-12.md 新建 + docs/features.md T65 节 + 看板 T64/T65 行。验证：前端 tsc/build 绿 + E2E T17 绿 + Playwright 双视口 DOM 断言全绿（maxWidth/头像几何/吉祥物 svg/动效类名/流式光环）+ 后端全量 1688 绿 2 skip。
- **T63 验收工作流修复全链落地（2026-12-11，本 commit）**：见「当前任务」首行。改动清单——api/v1/auth/utils.py（set_fe_cookie 共享助手，FE_COOKIE_DOMAIN=.cjyuanai.cn）+ api/v1/auth/router.py + api/v1/auth/email_code.py（email_login 返回带 role；两登录通道 admin 都设 xy_fe=next）+ api/v1/middleware.py（admin 每个响应统一续期 Max-Age——修「cookie 1 天过期从不续期」）；api/v1/admin/release.py（status 带 stable_tag/next_tag、promote/rollback 落 tag）+ 新建 api/v1/admin/acceptance.py（GET /acceptance/list：目录列举防穿越 + 按 stable_tag 动态算状态，攒批口径=累积批次并集）+ api/v1/admin/router.py 挂载；api/v1/agent_docs.py（acceptance-<tag> 批次端点，tag 命中目录查表才放行）；新建 frontend/src/components/AcceptanceBadge.tsx（顶栏「验收预览」徽章，仅 admin 且 pending_review，60s 轮询，点击直达版本发布页）+ App.tsx 挂载 + admin/AcceptanceTab.tsx 重做（批次列表 + ✅已验收/⏳待验收状态徽章 + 点行进批次清单 + 流程规范 README 详情）；docs/acceptance/ 拆五批次+README（git rm docs/acceptance-checklist.md；CLAUDE.md 指针表/audit-weekly 引用同步）；deploy/Dockerfile.frontend（tag 自动取最新批次文件名写 version.json，零人工维护）；新建 scripts/deploy_smoke.py（部署冒烟=工作流测试关卡二，零 LLM，出口码 0/1）；docs/workflow.md 去五处「T63 落地中」标注 + features.md 后台管理节补 T63 小节 + backend-conventions.md 新增「灰度发布与验收流」节；test/test_release.py（+2 新用例 + tag 口径）+ test/test_agent_docs.py（+acceptance 批次端点用例）。验证：test_release 6 绿 + test_agent_docs 10 绿 + 后端全量 pytest 1688 绿 3 skip + 前端 tsc/build 绿 + 冒烟脚本本地链路实测健康（生产 cjyuanai.cn 部署后正式跑）。
- **交付工作流定版 + T63 立项登记（2026-12-11，docs-only 两 commit d1c3a39 + fe3c5cd）**：见「当前任务」首行。改动清单——新建 docs/workflow.md（全链 11 环节三测试关卡+攒批部署口径+回滚通道，用户定版）；新建 plans/acceptance-workflow-2026-12.md（T63 方案 C1-C6：cookie 补全+续期 / 顶栏验收徽章 / 验收文档分版本+动态已验收 / 打包推送节奏 / 部署冒烟脚本 / 工作流文档✅）；CLAUDE.md 文档指针表加行；看板 T63 行登记。**GitHub push 失败挂账（d1c3a39 errno 10054 + fe3c5cd 连接超时 + a63dbb6 本交接单 commit，只试一次不重试，随下次成功推送一并补推）；Gitee 由用户自推。**
- **分享页三反馈 + 截断排查三修（2026-12-11，本 commit）**：见「当前任务」首行。改动清单——frontend/src/components/MarkdownContent.tsx（citeTransform + citeMode prop + `a` 组件 cite: 拦截渲染 sup）；frontend/src/components/chat/MessageBubble.tsx（hasWebSources 门槛，两处 MarkdownContent 传 citeMode）；frontend/src/components/chat/SourcesBlock.tsx（默认折叠一行 + 展开才渲染全部）；frontend/src/components/chat/helpers.tsx（toSpeechText 剥 [N]）；frontend/src/hooks/useStreamingRead.ts（stripCiteFeed 跨 feed carry 状态机）；api/v1/chat/share.py（_meta_of/_has_web_sources/_cite_transform/_cite_links_core/_link_open_rule 守卫/_md_html cites 参数 + 页面壳 CSS sup.cite——分享页与前端同门槛同口径）；yuanai_core/core/chat.py（DeepSeek 原始通道 create 补 max_tokens——B4 截断修复补漏，最可疑根因）；db/migrations/versions/0046_ai_chat_archive.py + db/session.py（AIChatArchive.content 改 MEDIUMTEXT）；agent/job_poller.py（末批 flush 有界重试 3 次、失败标 failed，_last_flush 移 finally）；test/test_job_poller.py（2 新回归：末批 flush 恢复 done / 全败标 failed）；文档 docs/features.md（联网搜索条目补 2026-12-11 三改）+ docs/lessons.md #49 + 本交接单。验证：后端全量 1684 绿 3 skip + 分享三件 31 绿 + job_poller 19 绿 + 前端 tsc/build 绿。
- **T61 云边连接 v2 + T62 高并发预案全链落地（2026-12-10 谷时统一开工，本 commit）**：见「当前任务」首行。改动清单——**T61**：新建 db/migrations/versions/0045_agent_jobs.py（agent_jobs/agent_job_events 表 inspect 幂等）；新建 api/v1/agent/jobs.py（poll/claim/stream/result 四端点 + 清扫器）；新建 agent/job_poller.py（取活客户端 + jitter 退避 + ws 回退）；新建 api/v1/agent/pairing.py（5 端点）+ agent/pairing.py（本地配对循环 + CLI 横幅）；agent/main.py、agent/tray.py（配对状态 _pair_state/_start_pairing/_run_pairing、菜单「重新配对（换账号）」、auth 拒绝兜底改 _start_pairing、删 _inputbox_ps/_reinstall_flow）；agent/panel.py（配对卡 card-pair 替换 card-reinstall、/api/pair GET + /api/pair-restart POST、面板 HTML 2s 轮询）；api/v1/agent/router.py、workspace.py、projects.py（pending 队列单一事实源迁 jobs.py、在线状态分流）；frontend/src/components/DevicePairPage.tsx（/device 页面 6 位码输码五态轮询）+ AgentPage（设备列表/解绑）+ App.tsx 路由；yuanai_core/core/lc.py（get_provider_keys + KeyRotator）。**T62**：新建 db/migrations/versions/0046_ai_chat_archive.py（冷表）+ scripts/archive_messages.py（默认演练 --apply 才动）；db/session.py（get_chats 热冷合并）；api/main.py（lifespan 优雅停机 close 1001 + 清扫器收尾）；api/v1/middleware.py、config/settings.py（/health 扩展 + 大表预警阈值）；docs 三件（architecture/backend-conventions/features）+ 方案两文件状态段 + 看板 T61/T62 行。**测试**：test_agent_jobs/test_agent_pairing/test_pairing/test_job_poller/test_health_t62/test_lc_key_pool/test_archive_messages 新增全绿；test_panel.py、test_tray_reinstall.py 旧 reinstall 用例重写为配对链路（本次收尾修复）；api/v1/planet/store.py 三处 emoji print 改 logger + run_import 异常兜底标 failed（E2E T51 连挂根因修复）+ docs/lessons.md #48。验证：后端全量 1682 绿 2 skip + planet 回归 22 绿 + 前端 tsc/build 绿 + E2E 全量 20 绿 1 skip。
- **T58 工具执行时长渲染 + 每周全面审查立规（2026-12-09，本 commit）**：T58 见「当前任务」T58 行。改动清单——frontend/src/components/ChatPage.tsx（tool_start 两分支挂 startedAt；tool_end 结算 duration 秒 1 位小数并剥离 startedAt）；frontend/src/components/ToolCallCard.tsx（fmtDuration 分秒口径 + 执行中 1s interval 实时计时 + done/error 单步时长渲染）；frontend/src/components/chat/MessageBubble.tsx（折叠头「· 总用时 Xs」，some 门控）；frontend/src/components/chat/helpers.tsx（encodeMsg 落库前剥离 startedAt）；frontend/src/types/index.ts（ToolCall +startedAt 注释）；文档 plans/tool-duration-2026-12.md 新建 + features.md T58 段 + 看板 T58 行。**每周全面审查立规**：新建 docs/audit-weekly.md（六类清单+执行记录表）+ CLAUDE.md 纪律 #14 + 文档指针表一行 + 交接单常驻行。验证：tsc/build 绿 + E2E 全量 19 绿 2 skip（123.5s）。
- **T57 云端为核心·本地按需推荐（2026-12-09，本 commit）**：见「当前任务」T57 行。**GitHub push 失败挂账（errno 10054，只试一次不重试，随下次成功推送一并补推）；Gitee 由用户自推。**改动清单——api/v1/chat/router.py（`_OFFLINE_SYSTEM_PROMPT` 重写：云端主身份+按需口径；CC 回退提示词重写删强制自报/结尾引导；`_install_guide_snippet` wants 窄化为 安装/环境/配置；`_install_guide_injection(prompt, user_id)` 已装分支；新增 `_local_install_note(user_id)` 按绑定状态注入口径；两处调用点传 user_id）；api/v1/agent/router.py（`_get_agent_status` 追加已绑定但离线设备条目 online=false）；api/v1/chat/share.py + yuanai_core/core/views.py（说话人「云端兜底」→「云端小元」）；docs/agents/cloud_fallback.md（身份卡重写：不强制自报身份、按【本地终端安装状态】口径）；frontend/src/config/agents.ts（云端小元标签）；frontend/src/components/chat/ChatView.tsx（徽标「Claude Code · 云端模式」）；frontend/src/components/ChatPage.tsx（在线判定带 a.online + hasLocalDevice 状态）；frontend/src/components/chat/Sidebar.tsx（离线悬浮提示按 hasLocalDevice 分流：有→启动引导/无→下载安装）；测试 test_install_guide 4 新用例 + test_entertainment_mode/test_views_pure/test_session_share 口径同步。
- **消息操作按钮悬浮气泡遮挡 + CC 桥 UTF-8 乱码修复（2026-12-09，本 commit）**：见「当前任务」首行。改动清单——frontend/src/components/common/Tooltip.tsx（+wrapStyle prop 承接 chip flex 定位）；MessageBubble.tsx（14 处 yuan-tip → Portal Tooltip：自由复制/选区复制/朗读/复制/点赞/点踩/重新生成/更多操作/折叠平铺/委派切窗口/编辑取消保存，复制链接按钮改原生 title）；DiagramBlocks.tsx（6 处：HTML/chart/SVG 三组复制源码+分享）；agent/claude_bridge.py（stdout 增量解码器+行缓冲，块边界切分多字节 UTF-8 乱码修复）；test/e2e/test_e2e_ui.py（C8 无历史气泡 skip 兜底 + 长按目标改最早已完成气泡句柄、脱耦「停止生成」等待）。验证：探针 12（部分滚出按钮气泡完整可见）+ 乱码单测 + 全量 pytest 1584 绿 2 skip + tsc/build 绿 + E2E 全量 19 绿 2 skip（109.6s）。
- **T56 CC 工作流 + 项目工作台全链落地（2026-12-09，本 commit）**：C1 迁移 0044（新建 db/migrations/versions/0044_projects_table.py inspect 幂等：projects 表+chat_session.project_id）+ db/session.py Project 模型与 CRUD（create 唯一索引幂等 duplicate/list 默认 active/get/update 软归档）+ 新建 yuanai_core/pure/project_name.py（云边共用名校验）。C2 新建 api/v1/agent/projects.py（列表/创建/切换/更新，登录守卫 + 切换设备绑定；_ws_project_call pending 队列 rid 关联 20s 超时；创建本机失败降级 machine.ready=False 人话）。C3 agent/cc_workspace.py（projects_root 解析链 + ensure_project 幂等 + handle_project_request）+ ws_client create_project/switch_project 消息与 on_project_request 注册（main/tray 双入口）。C4 桥接按项目 cwd：yuanai_core/core/schemas.py ChatRequest +project_id/project_name、api/v1/models.py、ws_client _handle_chat_request 透传、api/v1/chat/router.py claude-stream 按注册表解析下发 + /session/new project_id 守卫落库、db/session.py create_session/get_sessions 带 project_id、agent/claude_bridge.py _cwd_for/_cwd_snapshot/SessionStore project 镜像、agent/claude_loop.py _work_root 每调用解析（POLICY_ROOT 导入时快照不一致修复，test_claude_loop seam 同步）。C5 前端：api/index.ts（ProjectItem/listProjects/createProject/switchProject + streamChat/createSession project_id）、ChatPage.tsx（项目 chip/下拉切换/新建弹窗/会话过滤/currentProjectIdRef 镜像）。C6 docs/terminal-guide.md 重写（一步安装口诀为主路径）+ api/v1/chat/router.py _install_guide_snippet/_install_guide_injection（锚点截段+mtime 缓存，stream 离线与 claude-stream 回退两分支注入）+ claude_loop _install_hint。C7 测试 test_projects_api 18 + test_cc_workspace 17 + test_cc_bridge_cwd 6 + test_install_guide 6 + test_claude_loop seam 修复；文档五件套（features/lessons #45-47/backend-conventions/README/terminal-guide/验收清单 K/L/方案状态/看板/本交接单）。验证：新测试 47 项全绿 + 全量回归 1578 绿 3 skip + E2E 20 绿 1 skip + 前端 tsc/build 绿 + C4 端到端真实验证 + C6 注入冒烟。- **后台管理五件套 T52-T55 全链落地（2026-12-09，本 commit）**：新建 plans/admin-ops-2026-12.md 立项登记（现状盘点/业界对照表/拍板点 D1-D4）+ 看板 T52-T55 四行 + 本交接单。**T52**：新建 yuanai_core/pure/ip_region.py（ip2region 离线定位）+ api/v1/admin/user_analytics.py（按用户 PV 明细聚合，游客=IP 指纹）+ UsersTab 角色 Tab + UserAnalyticsTab 明细排行；ip2region xdb 入库随部署走。**T53**：新建 api/v1/admin/chats.py（会话列表 kind 分类 feedback/chat/violation + 详情 + 管理员回复）+ 新建 frontend/src/components/admin/UserChatsTab.tsx（分类筛选 + 聊天窗照搬 MessageBubble + 全文渲染）+ Sidebar 底部「问题反馈」入口（用户中途拍板：改沉底与回收站并列，不进顶部）+ ChatPage feedback 窗口（agentKind 'feedback' 显式化执行窗口判定）。**T54**：新建 yuanai_core/pure/moderation.py（AC 自动机分级预筛/惰性单例/扩展词库解析/flash 复核与外部 API 双预留）+ db/session.py AIReport 四列扩展（迁移 0043 inspect 幂等）+ add_moderation_report（message_id 幂等去重）/apply_auto_freeze（阶梯不缩短/admin 豁免）/resolve_report_false_positive（关单+解冻 ≤8 天判定）+ api/v1/chat/router.py 三挂钩（输入硬闸 403+4级工单 / /save 增量扫描 / 断连兜底落库扫描）+ 新建 api/v1/admin/moderation.py（standards 端点 + false-positive 端点）+ ReportsTab 重写（11 列/等级色/审核标准 Modal）+ admin/index.tsx 举报红点 30s 轮询 + 新建 docs/moderation-standards.md（AI 起草+管理员修订区）；requirements +pyahocorasick==2.3.1（阿里云镜像验证安装）。**T55**：撤销 T39（602f673）——auth/router.py 删 `_user_has_local_access` + 三处注入、agent/router.py 删 `_require_local_access` + 4 处守卫（含 screenshot）、前端 App/AgentPage/ChatPage/UserPage 恢复全员形态、ScreenMonitor 注释同步；测试反转（test_t39_local_access.py 删除、my-code 恢复自取码口径、versions 恢复普通用户断言、screenshot 打桩移除）；下载页最新优先+历史折叠复用既有形态。验证：test_moderation 15 项 + test_ip_region + 关联回归 23 项全绿；T54 全链冒烟（save 违规→工单+冻结→403→误报解冻→硬闸→恢复）+ T55 全链冒烟（普通用户取码/清单/带码下载 MZ 二进制）全通；冒烟数据已清理。补 HTTP 层测试：新建 test_admin_chats.py（T53 会话列表分类/详情/回复 6 项）+ test_admin_moderation.py（T54 标准文档/误报关单 4 项）10 绿。requirements 手工口径：恢复 HEAD + 追加 pyahocorasick==2.3.1 / py-ip2region==3.0.6 两行（本地专属大包 torch/faiss/streamlit 不进锁文件——历史口径）。E2E 全量随 18:35 谷时批次收尾。
- **T51 笔记编辑器换芯 CM6 全链落地（2026-12-08，本 commit）**：立项登记 + C1-C6 实现一次提交（原 docs-only 登记条目并入本批）。改动清单——frontend/package.json（+@uiw/react-codemirror 4.25.14 / @codemirror/lang-markdown 6.5.3 / @codemirror/autocomplete 6.20.4）；新建 frontend/src/components/planet/markdownEdit.ts（装饰纯函数区+ViewPlugin）；新建 frontend/src/components/planet/NoteEditor.css（工具栏+装饰样式全 CSS 变量）；frontend/src/components/planet/NoteEditor.tsx（换芯重写：CM6 装饰渲染+[[wiki]] 补全+图片粘贴+预览保留）；frontend/src/components/planet/PlanetReader.tsx（保存反馈编辑态可见修复）；frontend/src/components/icons.tsx（+10 内联 SVG）；scripts/notify_phone.py（微信推送结构化：小节标题/列表项）；test/e2e/test_e2e_ui.py（+T19）；.gitignore（**/data/session-archive/）；文档 features T51 段 / lessons #38 / 方案状态✅ / 看板 T51✅ / 本交接单。验证：T19 单条绿 + 前端 tsc/build 绿 + **E2E 全量 20 绿 1 skip（92s，18:35 空闲时段）**。
- **T50 知识星球大融合愿景调研 + GitHub 挂账销账（2026-12-08，本 commit）**：新建 plans/knowledge-fusion-2026-12.md（业界对照表/共识 8 条/现状积木/融合形态 L1-L3+记忆+文件层/拍板点 D1-D4/执行序）+ 看板 T50 行 + 本交接单。**GitHub 补推成功 ✅（bc369d5..26a4377 7 笔一次性补推，历史挂账全销）**；Gitee 由用户自推。零代码改动。
- **T48 账号切换 + 手机提醒脚本（2026-12-08，本 commit）**：见「当前任务」首行。改动清单——frontend/src/api/index.ts（savedAccounts 存储层：ACCOUNTS_KEY/ACCOUNTS_MAX=5/getSavedAccounts/upsertSavedAccount 去重首位+淘汰/removeSavedAccount/refreshSavedAccountUser/switchAccount 快照替换）；frontend/src/contexts/AuthContext.tsx（login 记住=upsert、不记住=remove；logout 首行 removeSavedAccount=退出即从本机移除；bootstrap/refresh 加 refreshSavedAccountUser）；新建 frontend/src/components/AccountSwitcher.tsx（顶栏下拉切换器：当前账号行进用户页/其他账号行免密切换/添加账号/退出登录，点外部+Esc 关闭，移动端只留头像）；frontend/src/App.tsx（顶栏头像 Link 替换为 AccountSwitcher，删 UserAvatar import）；frontend/src/components/LoginPage.tsx（已存账号选择器置顶+「使用其他账号」分割线+/login?add=1 模式跳过已登录重定向+提示文案+账号行样式）；frontend/src/components/icons.tsx（LogOutIcon/UserPlusIcon）；frontend/src/index.css（.account-menu-item hover/active）；新建 scripts/notify_phone.py（Server酱微信推送，data/phone_notify.json 存 SendKey，截断+失败不阻塞，待用户给 SendKey）；测试 test/e2e/test_e2e_ui.py（新增 T18 test_account_switch 独立 context）；文档 docs/features.md T48 段 / docs/lessons.md #37 / README 账号切换段 / plans/account-switching-2026-12.md 验证+状态 / 看板 T48 行 / 本交接单。验证：T18 单跑绿 + 全量 E2E 19 绿 1 skip（70s）+ 前端 tsc/build 绿；后端零改动。
- **T47 气泡位置设置失效修复（2026-12-07，本 commit）**：见「当前任务」首行。改动清单——MessageBubble.tsx（位置对齐从内层列改外层列，内层对齐保留列内元素定位）；test/e2e/test_e2e_ui.py（新增 T17 用户气泡位置设置用例，boundingBox 坐标 vs 视口中线）；文档 docs/features.md T47 ⑦修复段 / docs/lessons.md #36 / plans/pace-tts-width-2026-12.md 表格+验证+状态 / 看板 T47 行 / 本交接单。验证：T17 单条 21.9s 绿 + 全量 E2E 18 绿 1 skip（首轮 c8 峰时 LLM 偶发超时，重跑确认环境波动）+ tsc/build 绿。
- **T47 二次反馈四连修（2026-12-07，本 commit）**：见「当前任务」首行。改动清单——useStreamingRead.ts（模块级活跃态 setStreamingActive/isStreamingReadActive/onStreamingActiveChange + pendingCharsRef 积压计数 + finishingRef/maybeComplete 尾读自然收尾 + stripIndentFeed 缩进状态机 + wsRef 类型修正 + 合成零帧 fail-open 扣减）；MessageBubble.tsx（streamingReading 订阅镜像 + readActive=speaking||流式活跃 + toggleRead 互斥 + 双向互斥镜像 + 气泡对齐 bubbleAlign 左右行式/列式）；ChatPage.tsx（replay/stream/finish 三揭示路径 pendingChars>30 门控 + 围栏即时揭示分支在前 + acc/elapsed 归零）；helpers.tsx（toSpeechText 管线重排=先剥围栏再剥行内 + stripIndentedCode 缩进代码剥离 + FENCE_CLOSE_RE/stripCodeFences CRLF 容忍）；api/index.ts（BUBBLE_ALIGN_KEY/getStoredBubbleAlign/setStoredBubbleAlign）；SettingsPage.tsx（气泡布局设置卡靠右默认/靠左分段按钮）；文档 docs/features.md T47 段④-⑦ / docs/lessons.md #35 / plans/pace-tts-width-2026-12.md 二次反馈章节+挂账+状态 / 看板 T47 行 / 本交接单。验证：剥代码管线 25 项 sanity + 单元 1485 绿 3 skip + E2E 17 绿 1 skip + tsc/build 绿。
- **T47 气泡宽度自适应修正（2026-12-07，本 commit）**：用户二次反馈「太短的也不要全铺，现在依旧不行」——stretch 全铺第一版让短消息拉成整条横幅。修正=MessageBubble 列布局恢复内容自适应（外层 flex-start + 内层用户右/AI 左），仅保留 65%/85% 上限废除（短消息紧凑、长消息自然撑满 720 与输入区同宽）；features T47 段 / lessons #34 / 方案 / 本交接单同步。验证：tsc + build 绿。
- **T47 节奏围栏感知 + 朗读剥代码 + 气泡全宽批次（2026-12-07，本 commit）**：见「当前任务」首行。改动清单——helpers.tsx（FENCE_OPEN_RE/FENCE_CLOSE_RE 共用围栏口径 + stripCodeFences + toSpeechText 剥代码删占位）；ChatPage.tsx（paceFenceReveal 统一 replay/stream/finish 三揭示路径 + 文字步长切围栏起点 + paceRef.fence/paceReset 复位 + 删 768/480 媒体查询 85% 上限）；useStreamingRead.ts（stripFeed 跨 feed 围栏状态机 + carry + stop/finish 复位）；MessageBubble.tsx（气泡列 alignItems stretch + maxWidth 100% + 朗读改读 cleanContent）；文档 docs/features.md T47 段 / docs/lessons.md #33 / plans/pace-tts-width-2026-12.md / 看板 T47 行 / 本交接单。验证：围栏状态机 35 项 sanity + 前端 tsc/build 绿 + E2E 17 绿 1 skip。
- **T46 异步韧性修复批次（2026-12-07，本 commit）**：见「当前任务」首行。改动清单——后端 api/v1/chat/router.py（生成与 SSE 中继解耦：ev_queue/done_delivered/disconnected 三件套 + `_persist_orphan_turn` 断连兜底落库）；前端 ChatPage（工作记忆链 SPA 化）/ CandidatePanel（星球跳转 useNavigate）/ AgentPage（关系图节点+统筹+billing+两处说明书 Link 化）/ UserPage（充值 Link）/ MemoryPage（设置 Link）/ NotFoundPage（返回 Link）/ DiagramBlocks（e.source 校验）/ MessageBubble（选区跟踪+复制所选 chip+assistant 补结束 chip）；测试 test/test_orphan_save.py 5 项新增 + test/e2e/test_e2e_ui.py 导航定位全量 a[href] 锚定 + c8 消息行先 wait 再断言；文档 docs/features.md T46 段 / docs/lessons.md #23 补记 + #30-32 三新教训 / plans/async-resilience-2026-12.md / 看板 T46 行 / 本交接单。验证：后端全量 1502 绿 3 skip + E2E 17 绿 1 skip + 前端 tsc/build 绿。
- **T44-C3 前端模拟页 + 对话结果卡 + 数据集落库（2026-12-06，本 commit）**：后端工具侧 yuanai_core/tools/ecosim_tools.py（@tool run_ecosim，TOOL_CATEGORY="general"，参数 model/params_json/seed——model 白名单 lv/wolf-sheep、params_json JSON 解析人话兜底、**预览护栏强制步数 ≤200**、时序降采样 ≤60 点、不回帧、8s 超时；SimError 人话回传）+ _registry 登记 + tool_gate L0（纯计算无副作用）+ 统筹 system prompt 工具清单补行。前端：①模拟页 EcoSimPage.tsx + EcoSimPage.css（/chat/agent/eco，App.tsx 路由 + ChatPage resolvePanel 浮窗双形态 + LandingPage 首页入口卡）——参数面板（Select 模型切换重置参数、白名单镜像 LV 8 项/ABM 9 项含中文标签与范围、seed；深链 ?model=/?seed=/?参数 预填）→ POST /api/v1/simulation/run（参数本地数字校验先行，400/402 detail 人话回显）→ 结果区：结论卡 chips（终值/峰值/草占比/守恒量误差/灭绝红绿标）+ ABM SVG 字符网格动画（仅渲染非空格子 rect、播放/暂停/进度条约 4.5 帧/秒到尾自动停）+ recharts 时序折线（草右轴）/ LV 相图散点（≤120 降采样）+ 存为数据集（CSV BOM→uploadDataset 前端上传单点→id/名称回显）+ 问一问（结果摘要深链 /chat?ask=）；②ToolCallCard：AGENT_LABELS run_ecosim + parseEco/EcoSummary 专用结论卡（替代原始 JSON，解析失败回退 markdown）；③ChatPage tool_start isEcoTool → pageLink /chat/agent/eco；④icons.tsx 尾追加 Play/Pause/Flask/Leaf。**自测揪出并修复 3 个真问题**：①TS18048 s possibly undefined（summary 三元内无法窄化 → 空对象占位 + chips 由 result 三元守卫）②问一问断言 URL 无 ask 参数（ChatPage 消费后剥 URL——断言改输入框值）③**回归测试揪出 settings.py 语法崩坏**——system prompt 工具清单补行时把单引号长字符串拆成了两个物理行（补行的换行是物理换行非 \n 转义 → SyntaxError，后端进程因旧模块在内存而带病运行不报错，pytest 44 个 collection error 全链暴露）——改回单行 \n 转义，实测 import OK + 全量回归 1480 绿。验证：tsc + build 绿 + Playwright 24 项 DOM 断言全绿（页面壳/10 输入/空态/ABM 跑通 chips 6 项+网格动画+折线+图例/播放暂停切换/落库回显/LV 切换 9 输入+相图+守恒量 chip+无网格/问一问预填/深链预填 prey0=100 seed=7/超范围人话报错）。文档全同步：README 路由表行+功能段 / docs/features.md 生态模拟段 / 方案状态 ✅ / 看板 T44 行 ✅ / 本交接单。
- **T44-C1 模拟器 + C2 云端受控端点（2026-12-06，本 commit）**：新建 yuanai_core/pure/ecosim.py（纯 numpy/scipy 计算核心，无 config/db 依赖）——L1 Lotka-Volterra ODE（solve_ivp，输出种群时序+守恒量 H=δx−γlnx+βy−αlny 自检 conservation_error）；L2 狼羊草空间 ABM（NetLogo Wolf-Sheep-Predation 经典规则移植：离散草+被吃后 grass_regrow_time 步再生倒计时、能量>0 按概率繁殖亲子均分、U[0,2×gain) 初始能量、torus 邻域移动、狼吃羊/羊吃草/代谢 1）。护栏：参数白名单 SPEC 表 fail-closed（未知参数/超范围人话 SimError）、步数≤500/网格≤40/种群≤50000 硬顶、按步超时检查、RandomState seed 确定性。**自测揪出并修复 4 个真问题**：①params=None 未归一（改 or {}）②_reproduce kids 数组混入能量列（3 列 vs 2 列 vstack 崩）③固定初始能量=阈值方案→默认参数狼吃光羊后双灭绝+纯羊爆炸（50000 护栏触发，seed 1-8 扫描证实）→改 NetLogo 经典能量方案④连续草再生→狼全灭/羊爆炸（NetLogo 原始 50 狼/20 获能在离散网格下狼高概率灭绝）→离散草+再生倒计时；**默认参数经 seed 1-8 扫描定版：wolves0=20+wolf_gain=30 达 8/8 共存零灭绝，seed=1 涌现经典捕食-被捕食震荡（羊峰 127→狼峰 58 滞后→双崩→羊恢复→狼反弹）**；帧采样 ≤60 等距+末帧必含（首次实现在 400 步时末帧被上限截到 360，补 step==max_steps 强制入帧）。C2 端点 api/v1/simulation.py：登录 401 + 未知模型/参数白名单 400（**先校验后计费——参数错不扣费**）+ check_script_access 计费护栏（新增 quota_key 参数独立 sim_free 池，向后兼容，订阅/免费/付费三档复用零新基建）+ 超额度 402 人话 + 输出截断（引擎保证 series≤500/frames≤60/数值四舍五入）。ApiDocsPage 新增「知识线」组（补登 T43 GET /api/v1/elements + T44 POST /api/v1/simulation/run 两行 curl 示例）。验证：test_ecosim.py 20 项绿（LV 形状/守恒量/确定性/白名单/seed 校验 + ABM 震荡涌现狼峰滞后羊峰/确定性/帧采样等距末帧/字符集/纯狼灭绝/纯羊有界/超时/POP_CAP monkeypatch + 端点 401/400/402/截断/seed 可复现）+ 计费回归 16 项绿 + 活体冒烟全链过（401→登录→免费 2 次 200→第 3 次 402 人话→重置 sim_free→wolf-sheep 100 步 50 帧网格正确）。文档同步：方案状态/看板 T44 行/ApiDocs/本交接单。
- **T43-C3 对话联动 + C4 测试文档收尾（2026-12-06，本 commit）**：新建 yuanai_core/tools/element_tools.py（@tool get_element_data，TOOL_CATEGORY="general"，空参=118 索引/命中=修剪详情（删 xpos/shells/元素类别数组）/异常人话兜底）+ _registry 登记 + tool_gate L0 实测通过 + config/settings.py 统筹 system prompt 工具清单补行（引用元素用 [中文名](element:符号) 标注）。前端三联动：①ChatPage tool_start else 分支 get_element_data → 气泡「打开面板」pageLink `/chat/agent/elements?element=` 直达元素；②MarkdownContent a 渲染器拦截 element: scheme → react-router Link 芯片（圆角 accent 色 + 符号小字）；③深链消费（PeriodicTablePage useSearchParams ?element= 符号/中英文名自动选中+移动开 sheet；详情「问一问小元」→ /chat?ask= 预填输入框不自动发送，ChatPage 消费后 replaceState 移除）。内置数据集：api/v1/elements_data.csv 118×15 扁平 CSV → api/main.py 启动幂等 seed ensure_builtin_dataset（source='builtin' user_id=NULL 全员可见 + 删除保护双守卫）→ data/datasets/elements_118.csv 落库（_safe_dataset_path 合规）。**自测揪出并修复 1 个真 bug**：seed 调用先于 get_db 导入→NameError 被 except 吞掉 seed 永不执行（导入移入 try 内，实测日志 builtin dataset seeded id=156 rows=118）。测试：test_element_tools.py 11 项（加载 118/符号·英文名·中文精确·子串查找/工具索引·单元素修剪/异常/守门 gate L0/内置数据集幂等·注册用户可见 row_count 118·删除保护 False）+ 既有 gate/registry/elements_api 27 项全绿 + tsc + build 绿 + Playwright 7 断言全绿（?element=Fe 自动选中铁 + 中文编码锂 + 问一问预填 + ask 参数消费 + 无参数正常）。文档全同步：README 路由表行 + 功能段 / docs/features.md 知识线段 / 方案状态 / 看板 T43 行 ✅ / 本交接单。**GitHub 补推失败挂账（本 commit 一并推 8013ba4/de6917b 失败，errno 10054，登记挂账不重试，随下次成功推送一并补推）；Gitee 由用户自推。**
- **T43-C2 周期表页双形态落地（2026-12-06，本 commit）**：新建 PeriodicTablePage.tsx + PeriodicTable.css（/chat/agent/elements，App.tsx 路由 + ChatPage resolvePanel 双形态注册 + LandingPage 首页入口卡）——SVG 周期表（viewBox 1080×660、主表 18×7 + 镧锕两行、10 类语义色 `.pt-page` 作用域变量）+ 8 热力模式（电负性/原子半径/电离能/电子亲和/熔点/沸点/密度，HSL 210°→0° 蓝红插值 + 无数据灰态 + 渐变图例）+ 详情（桌面 380px 侧栏/移动底部 sheet：符号/中英名/8 属性卡/电子构型/同族电离能+同周期电负性两条 recharts 趋势线 ReferenceDot 高亮当前元素/问一问按钮/英文摘要）+ 移动横滑适配。**自测揪出并修复 3 个真 bug**：①类别类写 rect 上但 CSS 用后代选择器 → 全黑格子（类移到 g 对齐 pt-cell-heat 惯例）；②pick 恒设 mobileOpen → 桌面点格子出移动 sheet（isMobile 分流）；③详情侧栏无 isMobile 守卫 → 390px 视口残留侧栏（补 !isMobile）。验证：Playwright DOM 断言全绿（118 格/10 图例/类别色 Li #e11d48 He #64748b/热力 F 红 Fr 蓝 Og 灰/桌面侧栏 8 属性 2 图 2 参考点/移动 sheet 开合）+ tsc + build 绿。**踩坑**：/agent/elements 直接访问 404——路由注册在 AppLayout 内实际路径 /chat/agent/elements（与 memory/analysis 同款惯例）；截图脚本 text=Fe 超时——SVG text 不被 Playwright 文本引擎匹配，改 evaluate 按 textContent 找格子算中心点。
- **T43-C1 元素数据层（2026-12-06，8013ba4）**：Bowserinator Periodic-Table-JSON（MIT）经 ghproxy.net 国内镜像拉取（jsdelivr/raw.githubusercontent 均超时、mirror.ghproxy 截断）→ scripts/build_elements_data.py 转换（118 中文名硬编码 104+ 为 2016 IUPAC 新定名、类别/物态值域全映射、半径取 calculated、电离能取首值）→ api/v1/elements_data.json vendored 120KB → GET /api/v1/elements（登录鉴权 request.state.user_id + 模块级 threading.Lock 缓存）。test_elements_api 3 用例（401/118 条/字段完整+IUPAC 抽查）全绿。
- **T45 知识线总纲定版登记（2026-12-06，本 commit）**：用户定版「元素 → 化学 → 生化 → 细胞 → 生态」串成一条线——总纲 plans/knowledge-line-2026-12.md（五环节定位/工程量评估/平台积木全复用/执行序）+ T43/T44 方案各加知识线归属（起点/终点）+ 看板 T45 行。细胞环节定级教学级（「接近真实」不碰——科学问题非工程问题，调研结论入总纲）。零代码改动。
- **T43 元素周期表 + T44 生态模型模拟立项登记（2026-12-06，本 commit）**：用户立两大专题。调研——周期表：Ptable（网页事实标准+2026-03 iOS 版）/ptable.cn（60+ 字段）已饱和但都是「查」不是「问」；立项背景答用户之问（地图=服务、周期表=知识，静态知识印刷品已最优）+ 新变量三（LLM 跨元素推理/新能源材料时代/平台积木）。生态模拟：NetLogo=ABM 事实标准但桌面软件、Web 端空白、「模拟→动画→数据」割裂。两方案各含 D1-D4 拍板点（T43：定位 B+C 融合/内置静态 JSON/独立功能页；T44：谱系 LV+狼羊草 ABM/云端受控端点（T39 硬约束）/对话发起+落数据集/SVG+recharts 零新依赖）+ 看板 T43/T44 两行。零代码改动。
- **自动化用户面下线（A 保能力位）+ 文档收尾（2026-12-05，本 commit）**：T42 方案 A 选项收官。前端入口清零（SUB_AGENTS 三源删 automation 行→首页卡片/AgentPage/后台不再露出；侧栏执行窗口只剩 CC、关系图只留 CC 节点、App.tsx 路由与 ChatPage resolvePanel 删 automation、深链 kind=automation 不切换、LandingPage 功能入口卡删除）；历史可读（AGENT_CONFIG/senderFromTool/agentKind 类型/MemoryPage tab 保留，InputArea 输入·发送·上传全禁 + 只读提示「自动化 Agent 已下线，本窗口仅可回看历史记录」）。后端兜底：@automation 显式指定 410 人话 + 统筹委派工具移除（意图类别保留历史口径）+ 身份注入删 automation；_DELEGATE_TOOLS/exec_journal/share/voice/agent_calls 等历史口径点位逐一保留。保留不删：spiderlx 全链 + MCP run_automation + AgentAutomationPage/AutomationPanel 组件（能力位，浏览器自动化未来以「终端智能体的工具」形态回归）。测试 3 修 1 增（自动化 410 回归断言）+ 文档全同步（README 架构图/执行体表/路由表/目录树/技术栈、features、ApiDocs、About、diagrams、方案落地记录段）。全量 1463 绿 3 skip + 前端 tsc/build 绿。**GitHub 补推失败挂账已销账（2026-12-06 随 T43/T44 立项 push 成功，323ed82..dff8476 一次性补推）；新挂账：f589a4a（销账）+ a72a4a2（T45 总纲）push 失败（errno 10054，只试一次不重试），随下次成功推送一并补推；Gitee 由用户自推。**
- **T42-C4 测试 + 真机验证（2026-12-05，本 commit）**：test_browser_tools.py 20 用例（snapshot 树+ref 表合成与 4000 截断 / ref 格式校验防注入 / click·type 失效人话 / fill 回退 press_sequentially / wait_for 参数校验 / classify_error 可重试·致命·参数三分类）+ test_browser_manager.py 10 用例（启动成功·重用·launch 失败人话·上下文失败清理·停止·健康检查·截图锁定）。测试驱动修复：_alive 失效即清理语义统一（page 关闭/连接断开此前只判 False 不清实例，get_driver 与 except 分支不一致）。真机验证全链绿：真系统 Chrome 启动→打开百度（反检测下正常返回标题）→PNG/JPEG 截图→外部关页健康自愈清理→干净停止。全量 1459 绿 3 skip。
- **T42-C3 打包与依赖收敛（2026-12-05，本 commit）**：spec 删 15 行 selenium hiddenimports 换 Playwright 登记（sync_api/_generated/_impl._driver/_connection + greenlet C 扩展）+ browser_tools 三件 + spiderlx 新模块（core.browser/anti.cdp/anti.ua/anti.cookie）；datas 段加 collect_data_files('playwright')——无官方 hook，node driver 必须随包分发（frozen 下 _driver.py 按 __file__ 相对定位 _MEIPASS）；agent.audit 执行体保留（用户面下线另行处理）。验证：spec 语法过 + 15 个登记模块全部可导入 + 全仓库 selenium import 零残留（仅注释/文档史实）。真机打包在 C4。
- **T42-C2 结构化感知三件套 + 意图分组重写（2026-12-05，本 commit）**：新建 agent/tools/browser_tools/（core 12 个生命周期工具同义迁移 + perception 四件套）。browser_snapshot=aria_snapshot 结构树 + 自建 ref 映射（实测 1.58 aria_snapshot 无 ref 输出→JS 注入 __pwref 属性，文档序编号，隐藏元素过滤）；click/type 走 [__pwref] locator 精确操作（ref 格式校验防注入、失效人话提示重新 snapshot）；wait_for 文本出现/消失替代固定 sleep；take_browser_screenshot 降级为人看证据。audit_tools/browser_info_tools/selenium_tools 删除（audit 组随退役）、errors.py 换 Playwright 异常分类（可重试/致命消息关键词）。skill.yaml + 身份卡改写为结构化感知工作流。端到端假页面实测全绿（click/type/坏 ref/注入 ref/wait_for）+ 20 工具扫描正确。
- **T42-C1 浏览器底座换芯（2026-12-05，本 commit）**：browser_manager 换 Playwright 同步 API（channel="chrome" 系统 Chrome 零捆绑零镜像、反检测 init script + 随机 UA + no_viewport、launch 异常转人话「请安装 Chrome」）；spiderlx/core/browser.py 业务包装同义迁移（driver=page 兼容旧 shape、cookie 存档兼容 selenium 时代 expiry/sameSite）；接口形状保留使上层工具零改动。删除 selenium 全家（auto/web/selenium·playwrightdo/canvas/ui/cdp_events/anti cookie·ip）+ xiaoyuan 工具（模块级 import 断链随 C1 删 + _registry 摘除 selenium_xiaoyuan）；保留 save/urls/safe_fetch/anti.cookie.core（外部在用）。import 冒烟 + 全仓库 grep 残留仅注释。
- **T41 屏幕监控卡全链落地（2026-12-05，本 commit）**：agent/screen_capture.py 单事实源（mss 纯 Python Windows 截屏，JPEG q70 + 1280 等比缩放 + 显示器枚举）+ ws_client take_screenshot 请求（rid 关联、monitor 容错、线程池执行、内置兜底）+ 云端 POST /agent/screenshot（双守卫 fail-closed：登录 + T39 本地能力 + 设备绑定，WS 6s 超时人话、单次即焚不落库）+ 前端 ScreenMonitorCard（本地 Agent 页，直播式全屏视图：状态条/显示器下拉/间隔轮询关·5s·10s·30s/重新截图/全屏 API + Esc 退出，移动端横屏友好）。15 测试绿 + 前端 build 绿 + 端点冒烟 401/透传过。
- **T42 自动化智能体重构立项登记（2026-12-04，本 commit）**：用户「selenium重构吧，
  我现在已经不用它了，看看如何融合吧」+「那些都是早期我写的，也是本项目最初的
  样子」（指 spiderlx）——业界调研实证（连接器 > 可访问性树 > 截图视觉兜底；
  Playwright MCP 参考实现点击误差 3.2% vs 纯视觉 18.4%；截图=给人看的证据非 AI
  输入）+ 全链核实（selenium 从未进 requirements；spiderlx 是 vendored 早期自研
  框架，save_data/urls/safe_fetch/anti.cookie.core 必须保留；selenium 链外部用户
  仅 xiaoyuan.py 已禁用；playwright 1.58.0 已在 requirements 且 spiderlx 有原型
  channel="chrome" 反检测全套；browser_manager 是唯一接口层；spec 15 行 selenium
  hiddenimports 换血点明确）→ 方案 plans/automation-playwright-refactor-2026-12.md
  四 commit：C1 browser_manager 换芯 Playwright（接口形状保留+删 selenium 全家/
  审核预置/ui 死代码/cdp_events）/ C2 结构化感知三件套（browser_snapshot/click
  (ref)/type(ref)/wait_for——ariaSnapshot 优先 CDP AXTree 兜底，截图降级人看证据）
  / C3 打包（系统 Chrome 零捆绑零镜像）/ C4 测试+真机。拍板点 D1-D4 待用户拍板
  开工。看板 T42 行 + 任务 #64。零代码改动。
- **T41 屏幕监控卡立项登记（2026-12-04，本 commit）**：用户「自动化智能体是不是有一个
  电脑显示的监控，看看能不能加到本地智能体页面」+「这个界面做的跟会议直播一样，
  手机访问可全屏横屏」——核实：monitor_tools（take_screenshot/list_monitors，mss）
  即「截图监控」能力，现状仅自动化 LLM 经 monitor 意图组可调、无用户 UI；设计复用
  T37-C1 cwd 的 WS 请求-响应通道零新基建（本机 take_screenshot 消息 → 云端
  POST /agent/screenshot 双守卫 → AgentPage 屏幕监控卡 + 全屏直播式视图手机横屏）；
  拍板点 D1-D3 待用户拍板开工。方案 plans/agent-screen-monitor-2026-12.md +
  看板 T41 行 + 任务 #63。零代码改动。
- **T39 本地 Agent 能力对普通用户不开放（2026-12-04，本 commit）**：前后端同守
  权限收敛——后端判定单点 `_user_has_local_access(user_id, username, role)`
  （admin / CC 桥接白名单 / enabled 设备行含管理员签发待装码 → True），三处用户
  载荷注入 has_local_access（密码登录/邮箱登录//auth/check）；端点守卫
  `/agent/my-code` GET/POST、`/agent/download-exe` → 无权限 403、
  `/agent/downloads` → 空清单平滑降级（/status/commands/cwd 已有设备守卫、
  /register 公开、exe 更新走静态 version.json 不受影响）；前端 fail-open 显隐
  （`has_local_access !== false` 旧缓存放行防管理员闪失，安全靠后端兜底）：
  侧栏本地清单/ChatPage handleSwitchKind 单一漏斗/chatMode 默认 cloud/AgentPage
  仅用量卡/UserPage 隐藏本机 Agent 行+新增「用量与充值」入口/顶栏 AgentStatus
  链接与 /agent 路由。测试：新建 test_t39_local_access.py 5 用例 + my_code 补
  普通用户 403 + versions 空清单断言移至 t39 文件（auth_headers fixture 用户
  历史残留设备行，lesson #24 口径）；受影响 28 用例全绿 → 后端全量 1417 绿
  3 skip + build 绿 + E2E 17 绿 1 skip。文档：方案状态段+范围核实表 / 看板
  T39 行 / features.md 本地能力开放口径段 / lessons.md #29（权限收敛必须前后端
  同守——前端隐藏只是体验层，端点自己查角色）。
- **T37-C7 文档收尾 + 全量回归（2026-12-04，本 commit）**：T37 批 C1-C8 全落地
  收官——方案状态行 ✅（yuan-cc-experience-2026-12.md 状态段 + C8 段落地记录）；
  chat-ui-align 方案 C7 桌面打磨提案段补「✅ 已实施（T37-C6）五项结论」；
  看板 T37 行改全部落地 + T34 行 B 补实施落地；docs/features.md 三处同步——
  对话界面段补「小元体验批次·对话界面三项」（C4 节奏层 v2 阅读速度+拿全后
  缓冲重放 / C6 桌面打磨五项 / C8 气泡操作收敛双端同构）、知识星球段补 C5
  wiki 化（[[wiki-links]] 渲染+创建提示+反向链接面板）、CC 委派段补 T37
  桥接三项（C1 cwd 条 / C2 git 自建库约定 / C3 简洁风格+项目说明书注入）；
  docs/lessons.md 新增 #28（E2E 等流结束信号选全程存在的 DOM 证据——
  detached-wait 无匹配立即通过是陷阱）。全量回归：后端 1394 绿 2 skip +
  build 绿 + E2E 17 绿 1 skip。零业务代码改动。
- **T37-C8 气泡操作图标收敛（2026-12-04，本 commit）**：用户指令「图标有点多了，
  保留5个常用的，多余的折叠」——MessageBubble 操作行 10 图标 → 5 平铺 + ⋯ 折叠，
  双端同构。桌面 flat 5=朗读/复制/点赞/点踩/重新生成，折叠=分享/保存图片/修改/
  举报/继续生成（新组件 BubbleMoreMenu 锚定弹层：portal + getBoundingClientRect
  锚点 + 视口边缘向上翻转 + 透明遮罩点外即关）；移动 sheet 常用 5=朗读/复制/
  自由复制/点赞/点踩（自由复制保留常用区=2026-11-25 拍板核心入口不藏二级），
  折叠组=分享/保存图片/修改/举报/重新生成/继续生成/下载 HTML/下载图表 PNG
  （MobileSheetMenu 可选 moreItems + 「⋯ 更多操作」展开行，BlockLongPress 不传
  零变化）；折叠空平铺提升规则（纯图片消息等无常用入口时折叠项直接平铺，免
  「⋯」两步，双端同逻辑）；零改动=编辑态保存/取消、委派卡「去执行窗口」、
  自由复制结束 chip。E2E 新增 test_c8_bubble_actions_collapse（桌面 flat5+⋯
  弹层+遮罩关 / 移动长按 sheet 5 常用+更多操作展开+取消关+侧栏复位防污染 T7）；
  **踩坑修复**：流式空泡期（「正在回复…」首字未到）showActions=false → 行级
  长按处理器不挂载（空泡无内容可操作，符合设计）——测试先等「停止」按钮
  detached 再长按（停止按钮流全程在，比 stream-cursor 可靠：空泡期无游标）。
  后端全量 1394 绿 2 skip + build 绿 + E2E 17 绿 1 skip 两连跑稳定。
- **T37-C6 桌面 UI 打磨五项（2026-12-04，本 commit）**：AI 气泡底色独立变量
  `--bubble-ai-bg`（亮 `#cbd5e1` slate-300 加深一档 / 暗 `#1c2d4a` 抬升面）入
  CSS 变量表深浅两套，MessageBubble AI 常规气泡改走新变量（exec/委派/用户
  气泡不变，其余 --bg-tertiary 用点不受影响）；深色走查——Playwright 深浅双
  主题 dump 计算样式实测：亮=气泡 #cbd5e1 对页面底 #f1f5f9 对比清晰+正文
  #0f172a 高对比；暗=气泡 #1c2d4a 对页面底 #101a2c 抬升可辨+正文 #e2e8f0
  可读；身份行色点双主题可见。色点保留/exec 全宽左色条=零改动（拍板）；
  停止按钮位走查确认合规（流式期间恒在输入区右侧常显，桌面/手机同款，
  语音模式条仅 !loading 出现）=零改动。全量 1394 绿 + build 绿 + E2E 16 绿。
- **T37-C5 知识星球 wiki 化（2026-12-04，本 commit）**：`[[笔记名]]`/`[[笔记名|别名]]`
  网页端渲染为站内跳转（Obsidian 惯例）——MarkdownContent 加 wiki 三件套
  （_WIKI_RE/wikiTransform fence 掩码替换/WikiLinkChip/WikiInline 表格单元格），
  **回调存在才启用**（聊天气泡不传回调=纯文本零影响）；PlanetPage 挂载拉全量
  笔记标题集（wikiTitles memo）客户端解析——命中→jumpNote 分流（导图笔记切导图
  /自由笔记开面板），无匹配→「创建」胶囊（收件箱建同名笔记自动打开）；NotePane
  从 PlanetReader 抽出（阅读器/自由笔记面板共用）+ 底部反向链接面板（「反向
  链接 · N 条笔记引用本文」，0 条给引导文案）；后端 GET /notes/lookup（**必须
  声明在 /notes/{nid} 之前**，FastAPI 按声明序匹配）+ /notes/{nid}/backlinks
  （db backlink_notes：LIKE `%[[esc]]%` 转义 `\%_` + id 排除自身 + user_id 越权
  隔离 + 同名取最新）；PlanetTree 星球层级列出自由笔记行（「自由」小标）——
  wiki「创建」产物树中可见。测试 test_wiki_lookup_and_backlinks（同名取最新/
  缺失/越权隔离/反向命中/自身排除/LIKE 通配转义）+ 全量 1394 绿 + build 绿 +
  E2E 16 绿。
- **C8 + T40 立项登记（2026-12-04，本 commit）**：C8 气泡操作图标收敛入
  本批实施（用户指令「图标有点多了，保留5个常用的，多余的折叠」——
  MessageBubble 操作行实测 10 图标全平铺（朗读/复制/分享/保存图片/修改/
  点赞/点踩/举报/重新生成/继续生成）→ 5 平铺 + ⋯ 三点子面板，双端同构，
  实施顺序 C5 → C6 → C8 → C7 收尾）；T40 双端功能一致性挂账（用户立项
  「做界面时两个端尽量一致，只是操作方式略有不同；移动端功能可做简化，
  要不要做需要评估」——立规入 T37 方案 UI 立规表 + 新方案 plans/end-
  consistency-2026-12.md + 看板 T40 行 + 任务 #61/#62；已核实用户名修改
  web 端实际存在：顶栏头像/昵称 → /chat/user 用户页 UserPage.tsx
  （updateProfile 改名 + uploadAvatar 换头像），疑入口不明显非缺失——
  盘点含入口可见性评估）。零代码改动。
- **T37-C4 节奏层 v2（2026-12-04，本 commit）**：阅读速度可配（设置页
  「展示节奏」卡：模式开关 + 0.5x–2x 滑杆，默认 1x=8 字/秒，localStorage
  chatPaceMode/chatPaceSpeed）+ **拿全后缓冲重放**（replay 默认模式：done 前
  token 只进缓冲，done/stop/error 后 setTimeout 40ms tick 按阅读速度逐字揭示
  ——acc 时间比例累计，慢速帧不足一字挂起攒够再出，后台标签节流也走到终点；
  首字延迟=完整生成时间，用户拍板接受）+ 保流序条件化 flush（只在委派
  tool_start/tool_end 换泡前即时揭示，usage/任务卡/建议等挂载类事件不打断重放）
  + 停止语义（生成中停止=按阅读速度揭示完缓冲再收尾不丢内容；重放中停止=
  快进立即揭示完走正常收尾不标 stopped）+ 朗读同 tick 同步（停止揭示不喂
  朗读，保持 2026-11-26 拍板）+ p.closing 双收尾守卫 + 边到边 stream 模式保留
  （T33-C3 逻辑零改动）。测试：后端全量 1393 绿 + build 绿 + E2E 16 绿 1 skip
  （新增 test_pace_replay_shows_content_after_done：假桥接 E2E-PACE 回显唯一
  时间标记，断言 done 前 0.8s 文本不在页面、done 后 15s 内出现；发消息前等
  停止按钮 detached 防 T16 排队污染——三修：排队等待/历史残留换唯一标记/标记
  截断改 split 提取）。
- **T37-C3 小元简洁风格 + 项目说明书注入（2026-12-04，本 commit）**：新建
  docs/agents/project-overview.md（项目是什么/架构一句话/五类能力清单/用户/
  开发状态，正文 649 汉字 ≤800 护栏，随大方向同步更新）；云端三注入点挂载
  ——/stream 主提示（静态段 CAPABILITY_NOTE 之后、动态记忆之前，稳定前缀缓存
  结构不变）+ /stream 回退 _OFFLINE_SYSTEM_PROMPT 模块级 + claude-stream 回退
  offline_prompt——用户问「能干什么/项目是什么」直接可答；orchestrator.md +
  cloud_fallback.md 工作方式加简洁硬性风格（先给结论再展开，要点式，不铺陈
  背景）；T22 白名单 + llms.txt 加 project-overview（智能体面同步可见）。
  测试 5 项新（≤800 字护栏/加载器/两卡简洁风格/回退注入/端点无鉴权）；
  全量 1393 绿 + build 绿。
- **T37-C2 git 自建库约定（2026-12-04，本 commit）**：BRIDGE_SYSTEM_PROMPT 静态段
  追加【git 自建库约定】（写代码前检查是否 git 仓库，不是则 git init 自建——
  无需审批，commit 仍需云端审批）；bridge_policy `_DEFAULT_BASH_ALLOW` 补
  `Bash(git init:*)` 显式化（防未来收紧误伤）。回归：classify git init=allow /
  commit=review / push=deny + 提示词含约定断言；全量 1388 绿。
- **T37-C1 CC 窗口工作目录显示+调整（2026-12-04，本 commit）**：cwd 全链路
  ——bridge stream 开头恒 yield cwd_event（cwd+is_git+branch，rev-parse 取分支
  5s 容错）→ 云端 _bridge_sse 直通 SSE（不在拦截名单天然直通）→ 前端 'cwd'
  分支更新 cwd 条；切换走 REST POST /agent/cwd → WS set_cwd → set_project_dir
  （validate_target）→ cc_config.json 持久化 → cwd_response 回传（pending 队列
  与 list_commands 同构，rid 关联 60s 云端缓存 + 30s 前端缓存）；
  _require_bound_agent 401/403 守卫（呼应 T39）；validate_target 补系统目录
  拒绝（盘符根下首段判定，第一版 startswith 盘符前缀 bug 测试驱动修复）。
  前端：桌面=Cursor 式细条（路径+git 徽章+行内编辑 Enter/Esc），手机=身份卡
  图标+悬浮提示+Modal 弹层（不常驻路径条，业界惯例）。测试 17 项新
  （test_ws_client_cwd 6 + test_agent_cwd_api 11）+ bridge 7 处断言随 cwd 事件
  更新；全量 1386 绿 + E2E 15 绿 1 skip + build 绿。**实施揪出并修复真 bug**：
  C1 编辑误把 T36 query_agent_commands 整体替换成 _cwd_ws_call（全量回归抓出）
  ——已还原复绿；另 E2E 前发现后端跑在系统 python 无 RATE_LIMIT_DISABLED、
  前端 5173 挂——已按纪律重启为 venv python + RATE_LIMIT_DISABLED=1。
- **T39 本地 Agent 能力对普通用户不开放立项登记（2026-12-04，本 commit）**：用户
  「本地agent相关的就不提供给普通用户了」+「和其他所有待办统一六点后执行」——
  普通用户=纯云端对话体验（隐藏侧栏本地清单/Agent 下载引导/CC 环境面板 + 后端
  端点按角色守卫），管理员/设备绑定用户零变化；方案 plans/local-agent-scope-
  2026-12.md + 看板 T39 行 + 交接单。📅 2026-12-04 18:00 与 T37 同批开工。
  零代码改动（登记待 18:00 开工）。
- **T38 云边安全加固立项登记（2026-12-04，本 commit）**：用户问「云端链接本地会有
  安全问题吗」——结论已实证回答（方向安全：强制 wss/设备凭据/审批 fail-closed 基线
  三有）+ 风险三 + 加固四提案；方案 plans/cloud-edge-security-2026-12.md + 看板
  T38 行 + 交接单。个人自用阶段不动，商业化前开工。零代码改动。
- **T37 开工时间登记（2026-12-04，本 commit）**：用户指令「今天六点」→ 开工时间
  2026-12-04 18:00（此前误记「六天后」12-10 已修正）；session 定时提醒（18:00
  一次性）+ 方案状态行/看板 T37 行/挂账规划行/交接单同步。零代码改动。
- **UI 对齐行业通用立规固化（2026-12-04，本 commit）**：用户「注意对齐行业通用ui」→
  T37 方案加 UI 立规段（每个 UI 改动开工前先查行业基准产品形态再定，不自创；基准对照表：
  C1 cwd 条=Cursor 式、C4 语速=TTS 倍速惯例、C5 链接=Obsidian 惯例、C6=豆包/ChatGPT/
  DeepSeek 三基准）+ 沉淀长期记忆 ui-align-industry-standard。零代码改动（登记挂账等
  开工指示）。
- **T34-B 桌面打磨并入 T37-C6（2026-12-04，本 commit）**：用户「待办的ui打磨也对齐
  一下」→ chat-ui-align C7 段逐项拍板（底色加深走主题变量 / 色点保留 / 深色走查 /
  exec 保持 / 停止按钮位对齐键鼠）+ T37 方案扩为 C1-C7（C6=桌面打磨五项实施，
  C7=文档收尾）+ 看板 T37/T34 行 + 交接单。零代码改动（登记挂账等开工指示）。
- **T37 立项登记（2026-12-04，本 commit）**：用户五合一指令（CC 工作目录显示调整/
  git 自建库/小元简洁+阅读速度+拿全后重放+朗读同步/项目全局认知/wiki 化）→ 方案
  `plans/yuan-cc-experience-2026-12.md`（C1-C5 五 commit + 现状核实表 + 验证/不做的事）+
  看板 T37 行 + 挂账全局规划九项建议序（本批 → 自动化下线 → T34-B → T34-A P0 →
  T31 拍板 → 打包/语音/沉淀层/生产验收）+ 交接单。零代码改动（登记挂账等开工指示）。
- **T36-C5 live 审批验证双轮通过 + 决议类型错配修复（2026-12-04，本 commit）**：
  真 Agent+真 DeepSeek 零 mock 全链路验证——web CC 窗口发 git commit 链命令 →
  审批卡（同意执行/拒绝 + 命令展示）→ 同意=提交落地（temp 仓库 d1a1809）、
  拒绝=审计「用户拒绝」命令未执行。验证揪出真 bug：`stream()` 决议分支
  set_result(bool) 与 SDK loop `_wait_decision` 只认字符串 "approve"/"deny"
  错配——bool 落入 else None → 同意也全部误判「超时 deny」（单测全绿因为
  test_claude_loop mock 直接返回字符串，桥接适配层从无测试）。修复：
  `_wait_decision_future` 源头映射 `"approve" if result else "deny"` +
  保留两处诊断日志 + 回归测试 2 项（test_claude_bridge_interaction 9 绿）。
  文档四处同步：lessons.md 教训 #27（跨层适配器类型契约必须端到端验证）、
  bridge-interaction 方案/看板 T36 行/features.md T36 段。
- **T36-C5 E2E 三用例落地 + 两个前端真 bug 修复（2026-12-04，本 commit）**：
  新增 test_cc_window_todo_card / test_cc_window_question_card_reply_continues
  / test_cc_window_slash_menu_and_expand——真协议假桥接（_FakeBridgeAgent 用
  真 AgentWSClient 连云端 WS，脚本化回 sender/token/todo/question/done 事件，
  E2E 设备行绑定 admin，零 LLM 零 API 消耗）+ _drain_text 按内容匹配 drain
  共享队列（防三测试串扰）+ _switch_to_cc_window 先顶栏回主对话（防前置用例
  把共享页带到后台路由）。**调试揪出两个真 bug**（浏览器 SSE 探针实证事件
  全达浏览器但卡不渲染）：① MessageBubble TodoListCard 原 `!isExec` 门挡住
  CC 独立窗口（ChatView agentKind≠chat 全 exec 形态）——todos 只由 CC 发出，
  窗口本身恰恰是清单主战场，改与提问卡同门槛 `!isDelegation`；② 同块事件
  批次内 messagesRef 与 state 失同步——todo/question 分支只 setMessages
  (updater) 不写 ref，done 收尾从陈旧 ref 重建数组把卡片抹掉（假桥接秒回
  事件全在同一 SSE chunk 必现），两分支改「从 ref 算新数组 → 同步写 ref +
  直值 setMessages」。全量 pytest 1379 passed 3 skipped（-m "not slow"）+
  E2E 13 绿（2 slow 留谷时段）+ 前端 build 绿
- **T36-C4 审批启用核实（2026-12-04，零代码改动纯结论回填）**：curl 实测
  清华镜像 403 拒绝、阿里云有包（win_amd64 wheel 至 0.2.99 vs PyPI 官方
  0.2.189）；关键核实——审批流不依赖 claude-agent-sdk（P0 自建 loop
  `claude_loop.run_sdk_loop` 用 `anthropic` SDK，venv 1.15.0 已装 +
  requirements 锁定，全仓库 claude-agent-sdk 零引用）；本机实测
  endpoint_compliant()=True + 凭证在 → auto 模式（main/tray 构造处
  sdk_mode 缺省 None）审批即启用，零安装零阻塞。审批链测试
  test_claude_loop 14 项全绿（review 同意/拒绝/超时 deny fail-closed）。
  结论回填方案 §拍板记录 + 看板 T36 行改开工状态；live 审批验收
  （真 DeepSeek API）留谷时段。**顺带 C5 文档落地**：docs/features.md
  CC 委派工具段补 T36 交互面能力（斜杠命令/任务登记/询问用户三缺口全链）
- **T36-C3 前端任务清单卡/提问卡 + / 命令浮层（2026-12-04）**：新建
  TodoListCard（只读观测：pending/in_progress 旋转/completed 删除线 + 计数
  + 正在执行 + 50 条滚动 + todo-in 动画）/ QuestionCard（问题 + 回复继续
  提示）/ SlashCommandMenu（claude 窗口输入 / 弹出，点选/回车填入、↑↓
  移动、Esc 关闭）；ChatMessage 加 todos/questions 字段；ChatPage todo
  整组替换挂当前气泡 + question 挂当前气泡（上限 5）；MessageBubble 渲染
  两卡 + 正文/复制剥【提问】行（问题卡单列防重复）。命令浮层数据源=内置
  /help /clear + 本机 .claude/commands 经新增 WS 通道查询（本机命令只有
  本机知道）：ws_client list_commands→command_list（异常降级空清单）→
  云端 query_agent_commands 60s 缓存 + GET /agent/commands（登录鉴权，
  绑定设备，离线/超时空清单）→ fetchSlashCommands 前端 60s 缓存。
  测试 11 项新（ws_client 4 + 端点 7）+ 全量 1378 passed 3 skipped +
  前端 build 绿 + 端点冒烟 200
- **T36-C2 桥接交互层（2026-12-04）**：新建 agent/bridge_interaction.py 纯逻辑
  模块（零依赖，dsh 桥接复用同一套）——斜杠命令展开（项目 .claude/commands 优先
  +用户级兜底+同名遮蔽、$ARGUMENTS/$1..$9 替换、frontmatter 剥离、命令名白名单
  防路径穿越、内置 /help 命令清单 + /clear 新会话）、TodoWrite 双形状归一化
  （旧 todos/新 newTodos、空 content 丢弃、字段强转 str、50 条上限）、【提问】
  标记行提取去重（上限 5）+ question_convention_prompt 提示段。claude_bridge
  接线：stream() 斜杠分支在锁与子进程之前（坏命令不占会话锁不烧模型；/clear
  清 SessionStore 映射）；SDK tool_start 与 CLI tool_use 双路径 TodoWrite→
  todo_event；两处 done 前【提问】→question_event；claude_loop 系统提示追加
  提问约定。测试 23 纯函数 + 7 流级集成（零子进程零网络）全绿；全量 1367
  passed 3 skipped
- **T36 桥接交互面完备化立项登记（2026-12-04，挂账待开工）**：用户立项「cc和dsh
  在web和手机的聊天界面展示方式也适配一下。可以发挥本地全部能力吗，比如说斜杠
  命令、任务登记、询问用户问题」——现状盘点（已有：流式/工具卡/审批卡 UI+decision
  通道/多轮 resume/停止联动；缺口：斜杠命令 headless 不展开、TodoWrite 状态未映射
  事件、审批流依赖装不上的 claude-agent-sdk、CC 原生不会主动提问）→ 方案
  plans/bridge-interaction-2026-12.md 五 commit：C1 协议层 todo/question 事件
  （dsh 可复用形状）/ C2 桥接层命令展开+TodoWrite 映射+【提问】标记 / C3 前端
  TodoListCard/QuestionCard+/ 命令浮层 / C4 SDK 国内镜像重试+审批启用（装不上
  维持黑名单+提问兜底）/ C5 文档+测试+回归；看板挂 T36 行；任务 #48-#52 登记。
  拍板两问两答：范围=本批 CC+dsh 复用协议（dsh 桥接本体随 T31）；节奏=登记
  挂账等开工指示
- **T35-P1 托盘菜单合并智能路由 + 图标单击直达终端（2026-12-03）**：原
  「终端对话」+「Claude Code 原生终端」合并为一个「打开终端」（default=True）
  ——`_smart_open_terminal` 智能路由（点击线程跑不阻塞托盘）：偏好 tui→内置
  终端不探测 / cc→原生 CC（未装引导面板）/ auto 默认→已装+Key+插件齐→原生
  CC、已装缺 Key 插件→通知「环境不完整」+面板补全卡、有 Key 未装→通知
  「约 2 分钟」+面板一键补全、无 Key→内置终端兜底（无凭证用户行为不变）；
  偏好存 agent_config.json `terminal_pref`（load/save_terminal_pref 读-改-写
  合并，非法回落智能）。托盘新增「Claude Code 环境」独立菜单项（D2，面板
  ?ccenv 锚点）；「打开 Web 对话」提级为「打开网站对话」。面板「Claude
  Code 环境」卡新增「打开终端默认方式」单选组（auto/cc/tui）+ POST
  /api/cc-env/pref + GET 回显 pref。**图标左键单击直达终端（用户追问「左键
  直接进终端，现在是进web」）**：pystray 左键单击=激活 default 项（_win32
  源码实证 WM_LBUTTONUP→Menu.__call__），「打开终端」默认项即左键直达；
  「进web」根因=桌面两个 Chrome PWA 网页图标（网站入口，保持不动）。桌面
  「小元AI Agent」图标新增 `--open-terminal` 参数（main() 单实例保护之前
  拦截）走同一套智能路由直进终端（托盘没在跑顺手拉起；bootstrap/安装器
  快捷方式带参数 + 新 exe 启动自愈改写老快捷方式）；防连点冷却从内存全局
  变量改落盘 terminal_launch.json（托盘左键双击/桌面双击跨进程共享只开一个
  窗口），`_spawn_builtin_terminal(notify)` 抽模块级双形态共用。测试
  test_tray_terminal 共 24 用例全绿（三态路由/智能四分支/异常通知/pref 持久化
  /main --open-terminal 分支在互斥体前/独立路由四分支/冷却拦截+落盘共享）
  + test_panel +1（端点读写+非法拒绝）；真机冒烟 auto→CC 启动、tui→TUI、
  菜单合并项齐全
- **T35-P0 面板「Claude Code 环境」页落地（2026-12-03，愿景第一步）**：
  新建 agent/cc_env.py（纯 stdlib ~570 行零新依赖，检测/补全逻辑可探测分层
  ——Node/npm/Git/CC/MCP/key 各层独立 check-then-act 幂等，将来换系统只换
  安装命令层）——扫描六状态、一键补全（npmmirror 镜像静默装 + winget 兜底
  + npm i -g @anthropic-ai/claude-code）、MCP 注册双形态（exe --run-mcp /
  源码 venv python mcp_server.py）、setx 11 变量白名单、验证 Key、还原
  环境（Node/Git 不动）；面板 card-ccenv 卡（2s 轮询 + 5s TTL 缓存 + 四按钮
  + _CCState 忙互斥 + 日志截断 + key 零泄漏）+ /api/cc-env 五端点；托盘
  未装 CC 改引导面板 ?ccenv 锚点；spec hiddenimports 登记。实现中修掉 demo
  两个坑（urllib 替代 PowerShell；Git 走 CNPM binary API JSON 两跳）+
  两个新坑（GBK 解码吞 claude 输出致 mcp 误判——_run 显式 utf-8；
  .cmd shim 走 cmd /s /c 包装）。51 项单测全绿（test_cc_env 30 +
  test_panel +7）+ 真机 live scan 六项全绿（node v24.15.0/npm 12.0.2/
  git 2.33.0/claude 2.1.205/插件已注册/key sk-c****）
- **T35 拍板完成（2026-12-03，AskUserQuestion 四问四答全按推荐）**：CC 优先
  / 托盘独立菜单项「Claude Code 环境」/ demo 吸收后不再单独发 /
  deepseek-v4-pro[1m]+v4-flash 可改；桌面打磨五项全做；自动化下线保能力位
  ——T35 方案拍板点改结果表 + 看板 T35 行改已拍板开工
- **T35 愿景定调 + 自动化下线评估入案（2026-12-03）**：用户定调「PC 就只是
  终端，智能体进入系统后检测环境和阅读说明书，甚至装进机器人 OS 熟悉运动
  机器人；本地智能体按此方向前进先开个好头；接下来做界面业界对齐和终端
  智能体」——T35 方案补愿景段（本方案=愿景第一步：环境自扫描自补全，检测
  补全逻辑纯 stdlib 可探测分层，为换系统留底座）+ 状态改已指令开工 +
  自动化智能体下线评估段（三选项对比，推荐 A 用户面下线能力位保留：
  前端不再露出 + 路由不接单，代码/协议/MCP 工具保留待未来以工具形态回归）
- **T35 本地入口整合 + CC 环境自部署立项（2026-12-03）**：用户给 demo
  （ClaudeCode-Deploy.py 五步一键部署）+ 问「自动扫描补全可行吗 + 多入口
  能合并吗」——调研（demo 逻辑全通读 + 本仓托盘菜单/panel/--run-mcp 协议
  入口实证）→ 方案 plans/local-entry-merge-2026-12.md：A 面板新页吸收
  demo（补 MCP 注册环节，demo 缺）+ B 托盘菜单智能路由合并（「打开终端」
  一个入口 CC 就绪→原生/未就绪→面板补全/无凭证→TUI 兜底）；拍板点
  D1-D4；看板挂 T35 行
- **T34 双调研设计（2026-12-03，f259502）**：新建
  plans/agent-version-update-2026-12.md（版本对应结论三问三答 + 现状全景
  + 耦合点清单十项 + 生产 bug 证据链 + 设计提案 P0 三修/P1 三治 + 验收
  口径）；看板挂 T34 行；chat-ui-align 方案补 C6 段 + C7 桌面设计提案段
  （现状 dump 表 + 业界三基准对比 + 打磨点五项 + 明确不做四项）
- **T33 聊天框 UI 对齐业界 C6 桌面端去手机化（2026-12-03，Commit 6）**：
  用户截图验收否决桌面实现（「头像为什么在下面/整体手机化/对齐成熟
  产品」）——MessageBubble 三处条件加 isMobile：showAvatar 仅移动端、
  AI 气泡 1px 边框仅移动端、左 3px 身份色条仅 exec 窗口或移动端；
  Playwright 双视口 dump 验证（桌面 1280 无头像/边框 0/无左条；手机 390
  保留微信式头像+边框）；E2E 12 用例全绿 + build 绿
- **T33 聊天框 UI 对齐业界 C5 文档+全量回归收尾（2026-12-03，Commit 5）**：
  新建 plans/chat-ui-align-2026-12.md（用户定调原文 + 三项拍板 + 现状根因
  三表 + 五 commit 落地记录 + 验证 + 挂账）；看板挂 T33 行；
  docs/features.md 对话界面段追加「聊天框 UI 对齐业界」小节（气泡头像/
  边界强化/微信式语音输入/流式节奏/后端流式体验五项）；E2E 新增两用例
  （test_hold_to_talk_overlay_lifecycle_and_cancel：假麦克风启动参数 +
  maxTouchPoints init script 注入触屏 + dispatch_event 合成 pointer 手势，
  只走上滑取消/<1s 两条零 ASR 分支；test_direct_command_reply_not_blank：
  直接命令回答完成后末行气泡非空）；E2E 12 用例全绿
- **T33 聊天框 UI 对齐业界 C4 后端流式体验（2026-12-03，Commit 4）**：
  ①追问预测后置——done 前串行调用删除（最长 12s 假 loading），新端点
  GET /chat/followups/{session_id}（最后一条 assistant 内容 →
  _followup_suggestions），前端落库/解码替换完成后火忘拉取挂气泡（避免
  tailSame 竞态）；旧 SSE suggestions 分支保留一个发布周期。②模式判定
  去阻塞——同步 llm.invoke 改 asyncio.to_thread 与历史构建并行 +
  CHAT_MODE_ROUTER_TIMEOUT 1.5s。③意图决策等待收紧 INTENT_AWAIT_TIMEOUT
  0.35s（决策缺失本地规则兜底，日志 intent=skipped）。④@automation/
  @analysis 伪流式——_chunk_for_stream 句末标点切块+40 字硬切+0.03s 间隔
  逐块 ev_token；直接命令 done 前补 token；had_tools 死变量清理。
  测试 test_intent_router_cloud.py 验证 0.35s 上限不影响（judge 均即时
  返回）+ test_api_chat.py 直调 _followup_suggestions 保留 + 全量 1269
  全绿 + 前端 build 绿
- **T33 聊天框 UI 对齐业界 C3 前端流式节奏层（2026-12-03，Commit 3）**：
  ChatPage 节奏引擎（paceRef 缓冲 token，rAF 40ms tick 按 30 字/秒揭示，
  首块 ≤8 字立即；非 token 事件前 paceFlushNow 保流序——事件锚定「最后
  一条消息」语义；done 有界尾速 flush ≤120 字立即否则 ≤3s setTimeout 循环
  揭示完，后台标签页不丢；stop/error/重连立即 flush+paceReset；sendMessages
  开头 paceReset）+ revealRef 每流回调（messagesRef.current 与 setMessages
  同步更新；finalReasoning 快照/流式朗读 feed 移到揭示时执行——视觉与
  朗读同步）+ done 重守卫 controller 防 flush 期间停止/新流让路 +
  display_content 兜底补齐（直接命令不空白）+ ChatView 滚动重写（贴底
  跟随+用户主动上滑 >40px 才冻结 upAcc 累计，120px 贴底阈值恢复，
  rAF 40ms 限频）。api/index.ts onDone 签名加 displayContent
- **T33 聊天框 UI 对齐业界 C2 移动端微信式语音输入（2026-12-03，Commit 2）**：
  新建 useHoldToTalk hook（VoiceCall 纯搬移 encodeWav16k→voiceUtils.ts、
  MediaRecorder 生命周期；状态机 idle/recording/recognizing + 上滑两档
  60/120px 分发 send/transcribe/cancel + <1s 或 ASR 空文本取消；onstop
  闭包读旧 state 档位走 slideZoneRef 同步）+ HoldToTalkOverlay 全屏浮层
  （pointer-events:none 纯展示，手势挂「按住 说话」条 pointer capture；
  档位高亮/时长/波形 CSS 动画）+ InputArea 空输入触屏发送位变麦克风、
  单击切语音模式条（键盘图标切回）、isComposing 保护中文输入法回车；
  桌面不加；VoiceCall 弹卡保留并存
- **T33 聊天框 UI 对齐业界 C1 气泡头像化+边界强化（2026-12-03，Commit 1）**：
  新建 chat/Avatars.tsx（UserAvatar 头像图回退首字圆/AgentAvatar 身份色块
  +首字），App.tsx 顶栏复用消除重复；MessageBubble 微信式横向行（头像列+
  内容列），删除用户气泡昵称行，exec/委派任务卡保持全宽无头像；AI 气泡
  1px 边框强化边界；桌面 max-width 75%→65%，手机端 padding 12px 8px +
  气泡 90%/94%→85%；新建 useTouchDevice（pointer:coarse 优先 +
  maxTouchPoints 兜底）
- **T32 候选笔记人话化 C3 文档+全量回归收尾（2026-12-02，Commit 3）**：
  新建 plans/candidate-humanize-2026-12.md（用户定调原文 + 问题/根因表 +
  三整改 + 文字→图片→视频演进路径表：文字渲染化✅/矢量图 mermaid-svg✅/
  位图生图挂账/视频远期）；看板挂 T32 行 + T30 行 P3 #11 加注「候选生成
  人话化已落地 T32，经验沉淀层本体仍挂账」；planet-candidates 方案状态段
  加 T32 段；docs/features.md 候选区描述追加人话化改版；交接单三行。
  全量 pytest 1269 passed 3 skipped + E2E + build 全绿
- **T32 候选笔记人话化 C2 前端分段渲染（2026-12-02，Commit 2）**：新建
  frontend/src/components/chat/DiagramBlocks.tsx——从 MessageBubble 原样
  提取 MermaidBlock/SvgBlock/InlineHtmlFrame（props 不变行为零变化，约
  450 行搬移）+ 新增 DiagramMdContent 统一口径（splitSpecialBlocks 五段：
  html 沙箱 iframe / mermaid→SVG 图直渲 / svg 直渲 / 代码块 / markdown
  排版）。候选区 CandidatePanel、星球笔记 PlanetReader、编辑器预览
  NoteEditor 三处全部改分段渲染——md 符号不再裸露，采纳晋升后图继续渲染
  （闭环）。MessageBubble 改 import 引用，npm run build 绿
- **T32 候选笔记人话化 C1 后端生成链+频率护栏（2026-12-02，Commit 1）**：
  ①candidate_worker.py _PROMPT 重写——summary 150-350 字轻量 markdown
  （结构克制不堆符号）+ 按内容配 1-2 张图（数据对比→markdown 表格可图表
  化；流程关系步骤→```mermaid 白名单 flowchart TD/LR、sequenceDiagram、
  pie 节点文字短；交互可视化→```html 可选；纯文字能说清不强行配图）+
  skip 强化宁缺毋滥；②新护栏「同会话 pending 未清不再生成」——
  list_candidate_notes(user_id,"pending",1,session_id) 非空 →
  {"skipped":"pending_unresolved"}（在每日限额前省 quota）；③settings
  默认值 candidate_trigger_msgs 6→8 / chars 1200→1600 / daily_max
  5→2（后台热配置可调）。测试 test_candidates.py 11 项全绿（新增 pending
  防重省 quota 断言 + _PROMPT 断言）
- **T30 P2-10-C5 文档+全量回归收尾（2026-12-01，Commit 5）**：README
  工具系统段 + docs/features.md 意图分类段改写（单一事实源
  intent_router.py + 云端第一跳/能力协商/本地消费矩阵/熔断开关口径）；
  方案 agent-relations-2026-11.md §8 #10 → ✅ 已落地 + §1 状态行（直发
  层留 10b 增量）；看板 T30 行更新。全量 pytest 1267 passed 3 skipped
  + E2E 10 用例全绿（首次失败=前端 dev server 挂，重启后恢复，服务管理
  纪律）+ 前端 build 绿
- **T30 P2-10-C4 本地消费云端决策落地**（2026-12-01，Commit 4，新 exe
  生效）：①schemas.py ChatRequest 加 `intent_decision:
  Optional[Dict[str, Any]] = None`（内部 WS 字段，不进浏览器协议）；
  ②ws_client _handle_chat_request 重建显式补 intent_decision 透传；
  ③main.py/tray.py 声明 features=[AGENT_FEATURE_CLOUD_INTENT]
  （本 commit 起云端才对新 exe 生成决策；claude_bridge 不声明天然排除）；
  ④orchestrator.py Tier1/1.5 重构：抽 _llm_fallback_classify（解析改用
  共享层 parse_llm_group 云边同口径，失败返回 None）+ 新增 _resolve_intent
  消费矩阵（direct 永远本地最优先→决策合法跳过本地分类与兜底
  cloud_rule/cloud_llm→决策缺失/畸形/未知 intent/非法字段完整 legacy
  local/local_fallback→fallback=failed 长低置信本地补一次兜底→
  fallback=disabled 不偷偷兜底→rules_version 漂移 warning 但仍消费，
  决策解析全走共享层 decision_to_intent 防御）+ stream() 消费改造
  （日志加来源字段）。测试 test_orchestrator_intent.py 13 项（矩阵
  逐条+classifier 置 None 证伪+黄金样本 legacy 逐字节等价）+
  test_ws_client_intent.py 4 项（hello features 独立键/透传/旧 payload
  None）+ 受影响子集 251 项全绿
- **T31 DeepSeek Harness 适配立项登记**（2026-12-01）：用户立项「除了
  claude code，也适配 deepseek harness」——调研（dsh=MCP 客户端即插件、
  stdio 直连小元AI MCP 可行；headless 不流式/无续聊需桥接层 session 映射）
  + 适配三层面 L1 终端+MCP 接入/L2 云端桥接/L3 @dsh 委派 + 风险（锁 npm
  版本薄适配），方案 plans/dsh-harness-2026-12.md + 看板 T31 行，
  建议 T30 C5 收尾后开工
- **T30 P2-10-C3 云端第一跳意图决策落地**（2026-12-01，Commit 3，旧 exe
  零感知零成本）：①settings 五开关（INTENT_ROUTER_ENABLED 总熔断/
  INTENT_ROUTER_LLM 兜底开关/INTENT_ROUTER_MODEL/LLM_TIMEOUT=1.2/
  MAX_CHARS=1200）；②api/v1/agent/router.py hello 存 features 独立键
  （不进 capabilities 防污染前端能力标签）+ get_agent_with_features
  （get_agent delegate 化）；③agent/ws_client.py features 参数 +
  hello payload 抽 _hello_payload()；④chat/router.py _judge_intent_llm
  （豆包 lite ainvoke + wait_for 1.2s 超时、截断 1200 字）+ 
  _build_intent_decision（direct→None / 规则高置信→rule+not_needed /
  长低置信兜底成功→llm+ok 0.7 / 开关关→rule+disabled / 兜底失败→rule+
  failed / 异常→None 不下发本地 legacy 兜底）+ chat_stream 条件全满足
  （开关开/有用户/非 force_cloud/backend 非 cloud/未 @定向/prompt 非空/
  对端在线且声明 cloud_intent_v1）提前 create_task 与历史构建并行、
  桥接块 await 非 None 才注入 intent_decision 键（旧 payload 形状不变）。
  **main.py/tray.py 本 commit 不声明 feature**（C4 本地消费就绪后再声明）。
  测试 test_intent_router_cloud.py 22 项（生成矩阵单测 + judge 超时/
  异常 + 桥接集成：feature 下发/无 feature 旧 exe 双态/离线/@定向/
  cloud/force_cloud/娱乐/空 prompt/direct/熔断）+ 四件套 82 项全绿
- **T30 P2-10-C2 命中率评估脚本 + 90% 门禁通过**（2026-12-01，Commit 2）：
  新建 scripts/eval_intent_router.py 只读取数（get_mysql_config + 独立
  create_engine 纯 SELECT，禁调 db.session.get_db() 防 DDL 副作用——测试
  用 AST 扫 import 锁死纪律；dotenv 加载与 settings 同源；SQL 过滤
  role=user/type=chat/sender/recipient 空或 user/orchestrator/agent_kind=
  chat/未删/近 N 天（北京时间 −8h=UTC 口径）；Python 精筛 <4 字/带图/
  data:image/META/DASHBOARD；--dedup 走共享层 _normalize 同口径）+ 测试
  13 项（过滤/去重/指标三分桶/门禁阈值/main 退出码 0/1/2/AST 纪律锁）。
  门禁结果（回填方案 §10）：dev MySQL 近 90 天 305 样本 → 免模型率 99.0%
  （候选 3 条全为长闲聊）；365 天 2588 样本（长消息 2124 条候选仅 13）
  → 99.5%——双窗口均过 90% 线，进 C3 放行。低置信样本导出 data/logs/
  intent_lowconf.jsonl（gitignore，勿提交）
- **T30 P2-10-C1 意图分类迁移共享层**（2026-12-01，方案任务 #10，Commit 1
  零行为变化）：①新建 yuanai_core/pure/intent_router.py——从
  agent/intent_classifier.py 全量迁移（IntentMatch/INTENT_TOOL_GROUPS/
  关键词表/直接命令正则/IntentClassifier/LLM_CLASSIFIER_PROMPT/单例），
  历史怪癖原样保留（空格归一化致 "start browser" 永不命中、"计划" 优先
  覆盖、simple_query 合并、0.4 阈值、<20 字跳过兜底）；新增云端第一跳
  契约件：RULES_VERSION=1 / AGENT_FEATURE_CLOUD_INTENT="cloud_intent_v1" /
  match_direct / score_intents / parse_llm_group（严格复刻 Tier1.5 dict
  序子串匹配）/ needs_fallback_llm 模块级包装 / make_decision /
  decision_to_intent（非法一律返回 None 走 legacy——失败兜底可感知）。
  顶层纯 stdlib，禁 import config/langchain/db；②agent/intent_classifier.py
  改兼容薄层纯 re-export（orchestrator/test_plan_tools/test_web_search
  存量 import 站点身份不变）；③exe spec hiddenimports 补
  yuanai_core.pure.intent_router。测试 test_intent_router.py 40 项（黄金
  样本 19 条含置信度精确断言/direct 三式/怪癖锁死/20 字边界/决策合法性/
  薄层身份断言）+ test_plan_tools + test_web_search 共 60 项全绿
- **T30 P1-9 per-agent 分层记忆全链落地**（2026-12-01，方案任务 #9，P1
  收官）：①存储层 yuanai_core/agent_memory.py——data/.yuan/{uid}/
  agent_memory/{agent}/：MEMORY.md 索引（≤200 行，## slug — 摘要自动维护）
  + 主题文件（frontmatter 命中统计，≤2000 字，slug 白名单防穿越，
  per-(user,agent) 锁+原子替换，写前先校验索引行数防孤儿文件）；②注入：
  云端统筹 system prompt 追加注入块（统筹=三 agent 索引、claude/automation
  =只自己，3000 字截断，引用式+提示用工具读全文）主路径+offline 双注入点；
  ③get_agent_memory 工具（TOOL_CATEGORY=memory，gate _L0 登记 + _registry
  登记）：双路径（云端直连文件/本地经 /api/v1/agent/agent-memory 设备凭据
  全量同步 1h 节流，离线读旧缓存兜底），删除类操作不暴露为工具；④网页
  记忆页 /chat/memory（三 tabs 分组+概览统计+主题列表展开/新建/编辑/删除；
  GET /chat/memory/agents + GET|PUT|DELETE /chat/memory/{agent}[/{slug}]
  JWT，/memory/agents 固定段定义在 {agent} 参数路由之前）；⑤执行窗口身份
  卡「记忆」按钮 → /chat/memory?agent= 深链（P1-7 挂账补挂）。踩雷：嵌套
  /chat/* 下内层 Routes 写 /chat/memory 实际匹配 /chat/chat/memory 404
  （相对路径教训 #21）；PUT 用 authHeaders 缺 Content-Type 422（#25）；
  E2E text=管理 被公告条文本抢匹配（#23）；新工具漏登记 gate 被守门员抓
  （#22）；plan_parallel 残留数据撑爆候选窗口 limit 40（#24，测试加
  try/finally 清理 + 存量清理）。测试 test_agent_memory.py 7 项 + E2E
  10 项（新增记忆页全链）+ 全量 1165 + 前端 build 全绿
- **T30 P1-8 Agent 管理页关系图落地**（2026-12-01，方案任务 #8）：Agent
  页新增「智能体关系」卡——内联 SVG 星型图（零图标库）：云端统筹居中蓝
  （恒在线绿点）、CC 棕/自动化橙环绕，虚线箭头连线=委派关系，线上标
  「N 次 · 总时长 · 最近 MM-DD HH:MM」（零通话标「尚无通话」），执行中
  节点脉冲环，节点在线状态点与侧栏同口径（/agent/status）；点击本地节点
  → `/chat?kind=` 深链直达该 agent 会话窗口（ChatPage init 消费参数），
  点击统筹回主对话；数据源新端点 GET /chat/calls/stats（agent_calls 按
  to_agent 聚合次数/总时长/最近通话/执行中数，只查自己，零通话也返回 0
  值，15s 轮询）。踩雷：stats 路由初放 /calls/{session_id} 之后被参数路
  由吞掉（返回 200 {"calls":[]} 迷惑性极强）——固定段路由必须写参数路由
  之前，教训入 lessons.md #20。测试 test_agent_calls_api +1 项（聚合
  口径/他人隔离/401）+ 全量 1167 + E2E 9 + 前端 build + 冒烟 200/401 全绿
- **T30 P1-7 Agent 会话视图落地**（2026-12-01，方案任务 #7）：执行窗口
  升级 Agent 会话视图（对齐 Claude Code Agent View）——①身份卡：在线状态
  + 能力声明 chips（该窗口 agent 多设备能力并集，中文标签同 #6 口径，最多
  4 枚）+ 在线设备悬浮提示 + 「任务 N」开关；②Agent View 式任务列表面板
  （新端点 GET /chat/calls/by-agent/{agent}：agent_calls 跨会话只查自己，
  新→旧，白名单外 400；db 行字典抽 _agent_call_row 共用口径）——一行一个
  通话任务（状态点 执行中脉冲/已完成/失败/已取消 + 通话时长 + 时间 + 产物
  数），15s 轮询；行点击 attach 进入=窗口只显示该通话指令块（i+task_id）
  与执行卡（d+task_id）（过滤横幅可退出，直聊发消息自动退出过滤），行尾
  箭头 peek=展开最近一轮摘要/失败原因不离开列表；桌面右侧面板/手机右侧
  抽屉；③直聊输入框沿用（chat_backend=local）。记忆入口随 #9 网页记忆页
  上线补挂。测试 test_agent_calls_api 2 项（归属/白名单/401 + 会话维度
  端点回归）+ 受影响子集 29 项 + E2E 9 项 + 前端 build 全绿 + 后端冒烟
  （/calls/by-agent 401/400/200 三态）
- **T30 P1-6 前端智能体清单落地**（2026-11-30，方案任务 #6）：侧栏切换器
  三窗口写死 → 智能体清单——①统筹置顶固定行（「统筹 · 小元AI」全宽一行，
  云端恒在线绿点，待审批红点=10s 轮询新端点 /chat/approvals/pending 按
  user 归属计数，红点引导回主对话处理审批卡）；②本地动态清单（CC/自动化
  两键）从用户侧 /agent/status 注册表派生（在线状态实时 + 悬浮提示=设备名
  +能力声明中文标签化：script_* 走 SCRIPT_LABELS，analysis/collection/
  automation/claude_code 兜底映射），离线置灰+下载安装提示不变；③窗口
  切换 lastSid 机制沿用；未读红点挂账（需 last-seen 追踪）。后端：
  approvals 注册表 user 归属化（_PENDING 值 {"fut","user_id"}，
  gate_wait 传 user_id + pending_count_for_user）；前端 Sidebar 重构
  （统筹行 + 动态清单行）。测试 test_tool_gate 12 项（含新归属计数用例）
  + test_rag_isolation 夹具修复（rag.MILVUS_HOST 是 import 时读 env 的
  模块常量——全量测试更早文件已导入 rag 时常量冻在 conftest 默认库、
  os.environ 赋值成空操作、客户端连上残留旧集合 released 态查询全 101；
  二分定位 + 夹具直接改写模块常量并重置 _db 缓存，残留库场景回归验证）
  + 后端冒烟（/approvals/pending 200 / /agent/status 裸数组）+ 前端 build 全绿
- **T30 P0 星型通话制全链落地（已提交 0bb280e）**（2026-11-30，五项一气呵成）：
  ①任务信封协议——task_event（task_id "c"+16hex/agent/status:working·
  done·failed·cancelled/phase/progress/duration_seconds）+ agent_calls 表
  （迁移 0042，inspect 幂等守卫）+ 流异常三收尾补 cancelled 终态不残留
  working 行；②事件流扩展——带 progress 的 working 事件回写阶段/进度；
  ③SSE 按 target 分流——_bridge_sse 内 journals 捕获委派执行事件（工具
  卡/进度/产物），执行内容经 flush_call 服务端直写执行窗口会话（agent_kind
  会话，指令块 "i"+task_id/执行卡 "d"+task_id 幂等），主对话 SSE 只收任务
  卡；前端 persistSession「剥」保留兜底；④摘要制——flush 返回 {win_sid,
  summary≤1500字, artifacts} → 附着终态 task_event → agent_calls.summary/
  artifacts_json + write_call_note 服务端注入主对话摘要卡（"n"+task_id，
  与旧前端摘要卡同构）；统筹上下文零执行内容；⑤通话卡升级——前端
  liveDelegates 升级携带 task_id/阶段/进度（指示条「XX 执行中 · 阶段 N%」），
  终态暂存 pendingCallNotesRef 流结束统一追加摘要卡（状态徽章/通话时长/
  产物计数/执行窗口跳转，同 id 保存幂等）；跨端/刷新由既有 15s syncPoll
  追平服务端注入摘要卡。双发 start 防重（LangGraph v2 同一调用双发）、
  停止生成/断流/超时三路径均补摘要卡。测试 28+ 新用例 + 冒烟
  CALL-NOTE-V2（通话 12 秒 · 产物 3 件断言）全绿
- **智能体关系架构重设计立项并拍板**（2026-11-30 用户定调并拍板）：不要群聊
  不要上下文污染；云端智能体是核心不是兜底；云-本地通话异步执行；主对话
  只展示进度与通话时长；本地智能体各自独立上下文可切换直聊。业界调研
  （superagent 辨析=无现成可照搬；可借鉴 Symphony 工单控制面/Anthropic
  子智能体隔离/agent teams 可寻址/Agent View/A2A 任务生命周期/分层记忆；
  AutoGen 群聊 7.8× token=反面教材）+ 现状探查（编排实际在本地、委派硬
  编码、三条污染根因、记忆无 per-agent、前端三窗口写死）→ 方案
  `plans/agent-relations-2026-11.md`：星型通话制 + 任务信封 + 分层记忆 +
  前端设计 + P0-P3 分阶段 + 拍板点 D1-D5。**同日用户拍板「按推荐来」
  （D1-D5 = B/A/A/A/A），任务清单 11 项登记（§8），附加「不偏离终极
  愿景」逐条对齐（§9）**，看板挂 T30 待排期开工
- **放量后红点立即消失**（2026-11-30 用户反馈）：后台放量成功后「版本发布」
  导航红点要刷新页面才消失——红点状态只在管理页挂载时拉一次，放量发生在
  ReleaseTab 子页内无人通知父级；ReleaseTab 加 onReleased 回调，放量/回滚
  成功后父级立即重拉 /admin/release 刷新红点（回滚也能让红点重新出现）
- **分享页 Mermaid/HTML 块沙箱直渲 + 代码块粒度分享**（2026-11-29）：
  ```html 围栏沙箱 iframe 直渲（自包含套壳 + sandbox=allow-scripts）；
  ```mermaid 围栏 srcdoc 内双 CDN 容错加载 mermaid 10.9.1 渲染图表——
  真浏览器（Edge）调试定位关键契约：**mermaid.render 会自行移除目标元素
  再把 svg 交回调用方**（初版 loader 直取 getElementById 空指针，div「凭空
  消失」即此因非解析器 bug）——.then 重建容器 + 剥 svg 重复 id，失败先清
  dmm1/错误 svg 残留再显示「图表渲染失败」文字；代码块分享 POST/DELETE
  /chat/share/message/{sid}/{msg_id}/block/{index}（确定性 ID b+sha256，
  只分享该代码块；前后端同一围栏索引口径）；冒烟 scripts/smoke_browser_
  share.py + scripts/smoke_block_share.py 全绿
- **分享页气泡对齐聊天气泡渲染**（2026-11-29 批次 commit4）：正文 GFM
  markdown（markdown-it-py 表格/删除线/任务清单/自动链接，HTML 全量转义，
  自定义 fence 语言标签头代码块）+ 消息分享标题改说话人短标题（「用户的
  消息」/「{sender} 的回复」不截正文——用户反馈初版摘录与气泡内容重复且
  过长）；会话分享气泡同口径；test_message_share.py 24 用例全绿
- **消息分享入口全端统一**（2026-11-29 批次 commit3）：api/index.ts
  shareMessage + ChatPage handleShareMessage（copyText 统一复制）+ ChatView
  透传 onShareMessage；MessageBubble 桌面操作行/块头/长按菜单分享入口；
  Landing/About 页脚品牌回链；docs/features.md 增补
- **手机块菜单统一 + PNG 高清 + 图片下载**（2026-11-29 批次 commit2）：
  长按菜单删「放大」恢复「查看/复制源码」（4590d21 只搬了下载的回归）+
  三块菜单同构复用同一数组；svgToPngBlob 按 viewBox 分辨率矢量重栅格化
  （2x-4x 封顶 2048）修 PNG 模糊；纯图片消息补操作行/长按菜单（保存图片）
- **单条消息分享后端**（2026-11-29 手机长按菜单升级批次）：share.py 抽公共
  页面壳 + 品牌两处回链 `<a href="/">` + POST/DELETE /chat/share/message/
  {session_id}/{msg_id}（确定性 ID m+sha256[:32]，幂等免索引）+ 渲染 ```svg
  围栏/图片 base64 内嵌（img 上下文不执行脚本）+ 22 用例全绿
- **生产白屏事故修复**（T28 跨容器文件操作 bug）：文件操作收口前端容器
  （入口脚本 sync/init/ops 通道 + html_data 共享卷 + release.py ops 轮询）
  + predeploy_check [5/5] 结构校验
- **生产冒烟测试**（test_prod_smoke.py 7 项纯 HTTP，部署后先跑再放量）
- **www 域名修复**：xy_fe cookie 带主域 + www 301 回主域（管理员从 www
  永远看不到 next 新版的根因；nginx 新增 www 301 server 块）
- **exe 工作模式聊天修复**：spec 打包 certifi 证书（依赖刷新后 langchain
  走 httpx，缺 cacert.pem → [Errno 2]；娱乐模式纯云端故未暴露）——已重建
  v20261128 上传覆盖发布，用户 exe 重启自动更新
- **E2E UI 自动化跑通**（9 用例）+ listSessions 429 崩溃兜底
- **Agent 下载卡三改**：历史版本折叠 + 指南简化 + 版本列表置顶（用户拍板）
- **T29 小程序生态立项登记**（方案+看板+任务清单九项，挂账待开工）
- T28 灰度发布全套（stable/next 双目录/cookie 分流/版本发布页/微信式红点/
  自动初始化）+ 部署前检查三修（nginx 语法雷/清华源 403 双源兜底/check 脚本
  对齐）+ 经验沉淀（docs/lessons.md +9 条、predeploy_check +nginx 校验）
- 立规入记忆：①「能在代码解决的不要交给我，只做推拉建」② 验收清单成文档
  给管理员（docs/acceptance-checklist.md，后台「验收规范」页）③ 手机用
  Chrome 弃微信（vivo 适配）
- 待部署批次 22+ commit（迁移 0041 + 验收 18 项清单）

## 下一步

- **云端 CC 立项已登记 ✅（2026-12-12，本 commit，docs-only）**：方案 `plans/cloud-cc-2026-12.md` + 看板 T68，未开工。**待用户过目 D1-D8 拍板点**——D1 部署形态=独立 Docker 容器 restart=always（建议）/ D2 入口=SSH CLI 兜底+网页派任务双通道（建议都做，CLI 先行复用 yuan textual 层）/ D3 车道 B 隔离=Firecracker/Kata microVM 起步（成本高先 gVisor 过渡）/ D4 分支=cloud-cc/<任务>→PR→管理员合入（已定方向）/ D5 修复边界=命令白名单（restart/revert/deploy/logs/磁盘）+人审，紧急热修通道暂不做 / D6 车道 B=管理员白名单内测→放量 / D7 队列=独立 cloud_cc_jobs 表复用 job_poller 模式 / D8 T38 安全加固前置先行。执行序=①T38 前置 ②车道 A（管理员自用：独立服务+CLI+修复闭环+分支模型）③车道 B（多租户沙箱池+配额）。**前置未完成不写功能代码。**

- **产物全量抽底批次已落地 ✅（2026-12-12，本 commit）**：所有非文字产物（mermaid/SVG/HTML/代码不分长短）全抽到气泡外底部横向排满换行 + HTML 320×200 顶裁缩略预览 + HTML 查看器滚轮自然滚动，探针 v9 22 项全绿。**GitHub push 成功 ✅（2026-12-12 一次成功 a2a5ed7..7b7839e——历史挂账 647a6ec/791439e/487e89d + 本批 7b7839e 一次性补推，挂账销账）；Gitee 由用户自推。** 部署要点：无迁移无 Agent 改动（纯前端批次），随攒批部署即可。Agent exe 打包待用户定（被打断处：agent/tray.py AGENT_VERSION 已预置 v20261212，未打包未上传）。用户自测路径（本地 5173 已生效）：①发「用 mermaid 画一张 20 节点的流程图，再给一段 Python 代码和一个 html 数据看板」——气泡里只剩文字，气泡下方横向排着图表缩略图/代码条/HTML 预览（放不下自动换行），点图表缩略图全屏大图（滚轮缩放+按住拖动平移），点 HTML 预览全屏网页（滚轮上下翻页不缩放、不带动聊天列表）②短代码（几行的 json 等）也在气泡外全量直显、不带迷你条。微信推送已发（2026-12-12 上一轮整批交付节点已推；本批增量并入下个整批节点一并详推）。**愿景登记（用户 2026-12-12 三条，不立即开工）**：①代码块「分享」功能=云端小元↔本地 CC 沟通关键媒介，产物精修与升级直接给 CC——关联 T61/T62 云边通道（作业队列/桥接已有，分享物交付形态待立项）②未来接生图/生视频模型时产物同本批口径（气泡外+缩略图，除文字外其他产物一致）——已入长期记忆 ③「试试代码做视频」——**试验已完成 ✅（2026-12-12，本 commit 前）**：matplotlib 动画 + imageio-ffmpeg（venv 内置静态 ffmpeg，pip 阿里镜像安装）合成 mp4——「城市 GDP 动态柱状图」7.1s/1280×720/420KB，本机渲染 13.9s 零 API 消耗；像素级验证三绿（可解码+时长 7.10s/三帧帧间差异 10-12 在动/86% 深色底+8.9% 彩条+文字）；演示 mp4 已拷桌面「城市GDP动态图-代码渲染演示.mp4」。**配音/读稿验证也完成 ✅（同日，用户问「可以有声音吗」「可以读稿吗」）**：Windows SAPI 离线中文音色（Microsoft Huihui）读稿合成 wav（405KB）→ FFmpeg `-c:v copy -c:a aac` 混流，视频流零重渲染，有声 mp4 0.47MB 流结构验证 OK（h264+aac 双流）；有声版已拷桌面「城市GDP动态图-有声演示.mp4」。**产品正式路径=平台 TTS 双源（T60 14 音色）读稿**：用户给稿/让 AI 写稿 → TTS 朗读 → 混流，按字计费很便宜；离线 SAPI 可作零成本兜底（音色差）。**下一步=视频产物进对话立项待用户拍板**（气泡外缩略图=首帧封面+时长角标 → 点击全屏原生 video 播放；生成路径=AI 写脚本→本地/云端执行→mp4 上传→META 带 URL；配音=平台 TTS 读稿；与 T45 知识线教学动画天然契合；生视频模型 API 后续评估）。**v2 升级完成 ✅（2026-12-12 用户反馈「机器感很强」「还是挺初级的」）**：①配音换平台 TTS 三段读稿（小元·少年梓辛，13.5s，/voice/tts 帧协议解析+分段缓存；SAPI 弃用）②视觉重做——圆角条/排名 ▲▼ 箭头/领跑高光/平滑缓动/大字年份/**分段字幕与读稿同步**/片尾卡/合成配乐（C-Am-F-G 和弦垫底，float64 防 sin NaN 教训）③17.8s 双流 1.46MB，像素验证（1s 淡入/7s 字幕/16s 片尾卡）；**桌面只保留一个文件**（原文件名覆盖，有声版已删）。

- **重复修复 + 图块简略形态已落地 ✅（2026-12-12，本 commit）**：后端草稿泄漏三通道 + 前端 done 兜底二次入队守卫 + mermaid/SVG 图块迷你条 + 简洁收紧，全链验证绿。**GitHub 推送（本 commit 后执行一次，失败挂账不重试）；Gitee 由用户自推。** 部署要点：无迁移（纯后端+前端批次）；**Agent exe 必须重打**（本批含 agent/orchestrator.py 改动——本地统筹循环草稿泄漏修复；云端两通道+前端随攒批部署即可，不重打则仅本机路径的重复修复不生效，云端直连与网页端不受影响）。用户自测路径（本地 5173 已生效）：①发「用 mermaid 画一张时间线图」——气泡里是一行「图表 N 行」条（不再直渲整张大图），点击全屏看渲染图、Esc/✕ 关闭；回答不再出现两遍相同图/结论 ②开自动朗读后发消息——文字随朗读出现且只出现一遍 ③随便问一句——回答明显更短（先结论后要点，两三段以内，搜索只给结论+来源）。微信推送本会话末整批发（详细版）。

- **实机反馈修复批已落地 ✅（2026-12-12，d332c11）**：气泡身份行打回/宽度塌陷/操作图标规则/编辑两步确认/揭示随播放/代码块缩小版六项全链验证绿。**GitHub push 成功 ✅（2026-12-12 d332c11 一次成功，b83dd0f..d332c11，无挂账）；Gitee 由用户自推。** 部署要点：无迁移无 Agent 改动（纯前端批次），随攒批部署即可。用户自测路径（本地 5173 已生效）：①发「测试」两字——自己气泡一行紧凑显示、无名字行；AI 长回复不超屏宽 2/3 ②AI 回复长代码——显示一行高代码条（语言+行数），点击看全貌大视图，Esc/✕ 关闭；点条上复制图标不弹大视图 ③生成中的回复无操作图标，完成后最新一条出现图标，历史消息鼠标移上去才出现 ④开启自动朗读后发消息——文字随朗读逐句出现（跟读节奏），读完后切其他会话再回来内容不丢 ⑤编辑自己历史消息——若其后有 AI 回复，保存按钮第一次点变红并提示「将清空其后 N 条」，再点一次才保存重发；其后无消息则一步保存。微信推送已发（2026-12-12 整批交付节点一推，结构化六项+验证+自测路径）。

- **每周六审查二跑已登记 ✅（2026-12-12，本 commit）**：三绿重验全过；T67+#36 验收清单已补建（docs/acceptance/2026-12-12-upgrade-batch.md）；新增挂账 ×2（#fff 硬编码 74 处批量修 / ErrorBoundary 组件单测）。**GitHub push 成功 ✅（2026-12-12 b83dd0f，c4002de..b83dd0f 共 7 笔含全部历史挂账一次性补推销账，无挂账）；Gitee 由用户自推。** 部署要点不变：前端新构建 + 后端镜像 python:3.12，无迁移无 Agent 重打。
- **T65 二次修正批已落地 ✅（2026-12-12，cb0a8b2）**：①用户气泡身份行上置（头像+名字在气泡上方，与 AI 同构；原微信式右侧头像无名字作废；66.67% 上限不变；双视口探针全过）②CC 窗口通用功能合并（气泡层 !isExec 全移除：分享/重新生成/继续生成/HTML-SVG 下载；后端 share.py 三守卫改 (chat, claude, automation) 白名单；仅保留流式同步读/追问预测/执行块平铺三条差异）③测试口径同步（执行窗口分享拒绝→放开）。验证：share 相关 37 绿 + tsc/build 绿。**GitHub 挂账已销账 ✅（2026-12-12 随审查二跑 b83dd0f push 后核实 cb0a8b2 已在 github/develop，无挂账）；Gitee 由用户自推。** 部署要点：无迁移无 Agent 改动（纯后端+前端批次），随攒批部署即可。用户自测路径（本地 5173 已生效）：①发一条消息看自己气泡上方有头像+名字（不再是气泡右侧）②CC 窗口点分享（会话/消息/代码块）不再被拦，分享页说话人显示 Claude Code。微信推送待发。
- **T66 框架能力补强 Top 1-4 已落地 ✅（2026-12-11 谷时开工当日完成，dea6174；2026-12-12 竞态修复 128363d）**：①异步去阻塞（to_thread + authstate 缓存 60s 主动失效 + 连接池参数）②ChatView 渲染减负（msg_id key + useStableCallback；startTransition 已回退——快照覆盖竞态致用户气泡消失，lessons #54）③orjson（自研 ORJSONFastResponse）④统一异常体 + request_id。验证：后端全量 1701 绿 3 skip + E2E 18 绿 1 flaky（单跑绿）+ tsc/build 绿 + 回退后 Playwright 探针 4 断言全过。**挂账**：Top 5-10（请求模型加固/上传流式落盘/热点 response_model/HTTPBearer/TanStack Query/ETag+ErrorBoundary+manualChunks）按证据排期；react-virtuoso 长会话虚拟化待立项调研。**部署要点：无迁移无 Agent 改动（纯后端+前端批次），随攒批部署即可。** **GitHub 挂账已销账 ✅（2026-12-12 随竞态修复 128363d push 成功——9d42b06..128363d 共 12 笔一次性补推：d1c3a39/fe3c5cd/a63dbb6/d922674/48f885c/3764be6/49582ed/1c40183/bb75fa3/dea6174/8a8b068/128363d，无挂账）；Gitee 由用户自推。**
- **T63+T64+T65 同批收尾链（2026-12-11，本批四 commit d922674/48f885c/3764be6/49582ed）**：①GitHub push 挂账**已销账 ✅**（2026-12-12 随 T66-2 竞态修复 push 成功，9d42b06..128363d 共 12 笔一次性补推，无挂账）；Gitee 由用户自推 ②打包 exe 已完成 ✅（v20261211：裸 exe 228MB sha256 e9b17ae0 + 安装器 226MB sha256 2e2cf2ed，dist/versions/）——**已上传发布 ✅（--upload 一键上传双产物，后台清单 sha256 核对一致，自动更新已指向 v20261211，令牌用完即清空）** ③微信推送已发 ✅。**部署要点（部署由用户执行）**：迁移 0045/0046 inspect 幂等自动执行；nginx 300s 空闲超时已由 T64 服务端 30s 注释帧心跳缓解（服务器侧无需改 nginx 配置）；Agent exe 必须重打（已打，本批含 agent 改动）。
- **分享页三反馈 + 截断排查批次已落地（2026-12-11，d91a58d）**：**GitHub 推送成功 ✅（2026-12-11，b241037..d91a58d——31a3d0e T61/T62 + d91a58d 本批一并补推成功，无挂账）；Gitee 由用户自推。**部署要点：迁移 0046 已含 MEDIUMTEXT 口径（新库直接正确；已在线的归档表冷热 content 列宽不一致需服务器 ALTER——见挂账行）。**留谷时验证清单（真实 LLM 消耗）**——①谷时发长回答复现（要触发联网搜索+长文），看后端日志 `DS流结束: finish=...` 不再 length 硬切（chat.py 诊断日志）②微信内置浏览器真机过一遍三改（上标/朗读/来源折叠）③豆包分支 max_tokens 实测再定是否补 ④前端 replay 重放期间刷新不落库缺陷（ChatPage 时序）修复候选 ⑤nginx 300s 空闲超时属服务器配置，随部署清单一并核。**用户自测路径（部署后，本地 5173 已生效）**——①联网搜索后看回答句尾 [N]：现在是蓝色小上标（不再是正文大数字），点击仍跳对应来源 ②开自动朗读：数字编号不再被读出来 ③回答底部来源：默认折叠成一行「来源 · N 个网站」，点开才展开全部网站 ④分享任一联网搜索会话：分享页同样上标+朗读剥号（分享页无朗读，核对上标形态即可）。
- **T56 CC 工作流+项目工作台已落地 ✅（2026-12-09 晚，单 commit 1018127，C1-C7）**：全量回归 1578 绿 3 skip + E2E 20 绿 1 skip + 前端 tsc/build 绿 + C4 端到端真实验证 + C6 注入冒烟；**部署要点：迁移 0044 自动执行（inspect 幂等）+ Agent exe 必须重打**（本批含 agent 侧改动：ensure_project/桥接 cwd/_work_root/WS 项目处理器）。**用户自测路径（部署后）**——①网站 CC 窗口顶栏点「项目」chip → 新建「官网改版」→ chip 显示项目名、cwd 条变为 %LOCALAPPDATA%\XiaoYuanAI\projects\官网改版 ②本机打开该文件夹：含 CLAUDE.md 模板/.claude/settings.json/scripts/hooks/.git ③选中项目后发「用一句话说出你当前所在目录」→ 回答指向项目文件夹 ④会话列表按项目过滤 ⑤再建同名项目=幂等不报错 ⑥非法名（a/b、con）被拦 ⑦问小元「怎么安装本地终端」→ 完整一步安装说明书（含 DeepSeek key 官方链接）⑧全新环境验证一步安装：下载→双击→托盘「打开终端」智能路由→无 key 落 yuan 终端。详见 docs/acceptance-checklist.md K/L 段。
- **T52-T55 后台管理五件套收尾完成 ✅（2026-12-09，d6641ec）**：18:03 用户在场即时开工——E2E 首跑 2 用例偶发超时（均紧跟真实 LLM 慢用例之后，隔离重跑两用例绿 + 全量重跑 20 绿 1 skip，判串扰非回归）→ **GitHub 挂账已销账 ✅（2026-12-09 随 T56 push 成功，80dc359..1018127 四笔 cec288d/962f4ae/d6641ec/1bd5192 一并补推）** → 微信推送已发 ✅；Gitee 由用户自推。requirements 收口已完（HEAD 恢复 + 追加 pyahocorasick 2.3.1 / py-ip2region 3.0.6）；前端 tsc/build 绿；T53/T54 HTTP 测试补强 10 绿；全量测试 1518 绿 3 skip。**部署注意**：本地 curl 清华 pypi 403（阿里云 pypi 200 兜底正常，predeploy_check [1/4] 会报 FAIL）——服务器上部署前先 curl 验证清华可达，服务器侧也 403 则 Dockerfile 主源临时切阿里云（或等清华恢复）。**用户自测路径（部署后）**——①后台「用户分析」页：按用户 PV 排行（游客标「未注册」+IP 省市）；「用户管理」页顶部角色 Tab 分组 ②对话页侧栏底部「问题反馈」发一条 → 后台「用户对话」页「反馈」分类可见、点开聊天窗可回复、用户端侧栏可见回复 ③后台「举报工单」：违规消息自动出工单（来源=AI 自动，等级/命中词/内容预览），「误报」=关单+解冻，「审核标准」按钮看分级表（管理员可直接修订 docs/moderation-standards.md）④普通用户登录 → 顶栏「本地 Agent」进 Agent 页：下载卡默认版本大按钮 + 历史版本折叠 + 安装码自取（重新生成/复制）→ 下载后本机运行注册即连接云端。**管理员复核**：docs/moderation-standards.md 分级表/处置阶梯为 AI 起草 v1，管理员按实际运营口径修订。
- **T51 笔记编辑器换芯已落地（2026-12-08，8f8c2b8）**：**GitHub 挂账已销账 ✅（2026-12-09 随 T52-T55 立项登记 push 成功，6610862..787f13e 一并补推）**；Gitee 由用户自推。用户自测路径（本地 5173 已生效）——知识星球 → 打开一篇笔记 → 点「编辑」：装饰渲染即时生效（粗体/斜体/标题/列表/引用/wiki 芯片着色，不用切预览）、输 `[[` 自动弹既有笔记补全列表（含「创建笔记」项）、Ctrl+V 或拖入图片自动压缩插入、工具栏按钮包装所选文字、「预览」切换全渲染（mermaid/图表/HTML 直渲不变）、「保存」后顶部出现「已保存」；手机端同体验。部署上线后同一路径再测。
- **T50 知识星球大融合愿景待拍板（2026-12-08 调研登记）**：用户拍板 D1-D4——D1 融合形态（三层合一 vs 先 L1+L3）/ D2 自动组织力度（全自动 vs 建议式——推荐）/ D3 与 T26 关系（并入 vs 先独立）/ D4 本地 vault 角色（纯云端 vs 本地源云端渲染）。拍板后立项实施方案并排期。
- **T49 平台原生 Web Push 手机通知挂账（2026-12-08 用户「平台原生记得挂账」）**：看板 T49 行登记，未立项未排期——Server酱 微信推送（方案①）已覆盖即时提醒，Web Push（PWA service worker + VAPID + 订阅页 + 云端触发点）是体验升级非刚需；立项时按 CLAUDE.md #13 先调研业界基准。
- **T48 账号切换已落地（2026-12-08，ef0bbe2）**：**GitHub 挂账已销账 ✅（2026-12-08 12:00 后补推成功 bc369d5..26a4377——7 笔一次性补推：b6fb674/02e239d/ef0bbe2/028cbf6/d944fa1/8b679af/26a4377）**；Gitee 由用户自推（origin 远程）。用户自测路径（本地 5173 已生效）——①顶栏点自己的头像/昵称：下拉出现当前账号行、「添加账号」、「退出登录」；②点「添加账号」：登录页顶部出现已存账号列表，用另一个账号密码登录 → 自动进入该账号对话页；③再点顶栏头像下拉：两个账号都在，点原账号一行 → 免密直接切回（不用再输密码），对话页昵称变回原账号；④「退出登录」后该账号从列表移除，再登录需输密码。线上部署后同路径再测。**手机提醒已打通（Server酱 SendKey 已配置并实测推送到微信）——之后每批完工自动推微信。**
- **T47 气泡位置失效修复已落地（2026-12-07，b6fb674）**：**GitHub 挂账已销账 ✅（2026-12-08 12:00 后随 T48 批一并补推成功）**；Gitee 由用户自推。用户自测路径（本地 5173 已生效，页面若一直开着先 F5 刷新）——①对话页看自己的气泡：现在应默认靠右（之前靠左/点了没反应是已修 bug）②设置页「气泡布局」卡：点「靠左」→ 回对话页自己的气泡移到左缘；点「靠右」→ 回右缘；刷新页面保持所选。部署上线后同一路径再测线上。
- **T47 二次反馈已落地（2026-12-07，bc369d5）**：GitHub 推送成功 ✅（ba5bcb7..bc369d5）；Gitee 由用户自推。用户自测路径——①对话页开自动朗读发一条带代码块的回复：朗读进行中，被读的最后一条 AI 气泡右下角朗读按钮应变成「打断朗读」图标，点一下朗读立刻停止（按钮与自动朗读同步）；整条消息只读文字，代码内容不读、也不是全部文字读完后再读代码 ②再开一次自动朗读并让它播完：播完气泡按钮应自动回到「朗读」（不再是打断状态）③文字出现的节奏应与朗读节奏基本同步（文字最多领先朗读一小句，不会全部显示完语音还在读）④点设置页：新增「气泡布局」卡片，默认「靠右」；切「靠左」后对话页自己的气泡移到左边（头像在气泡左侧），刷新页面保持；切回「靠右」恢复。挂账：stream 模式围栏符被 token 拆散极端边角（退化=按原速揭示无损坏）；同速门控阈值 30 字经验值（微调位置在 pace 三处门控+积压口径一处）。
- **T47 已落地（2026-12-07，7c3b148 + abde211 宽度自适应修正）**：GitHub 挂账已销账 ✅（2026-12-07 随 abde211 push 成功——挂账 e17486f/ba4f990/7c3b148/4e3cdc2/abde211 一次性补推，1e01a9e..abde211）；Gitee 由用户自推。用户自测路径——①对话页发一条带代码块的回复：文字按阅读速度逐字出现，代码块（``` 开头那一段）瞬间整块出现、不再逐字慢放，出代码块恢复阅读速度 ②开启自动朗读听效果：只读文字，代码静默跳过（不再读代码内容，也不再读「这里有一段代码」的占位话）③看聊天气泡：短消息紧凑不拉横幅、长消息撑满与输入框同宽——不再是小窄条，也不全铺。挂账：stream 模式（可选 30 字/秒）下围栏符恰被 token 拆散的极端边角——退化=该块按原速揭示、无损坏（replay 默认模式缓冲完整无此边角）。
- **T46 已落地（2026-12-07，e17486f）**：**GitHub 推送失败挂账（errno 10054，只试一次不重试，随下次成功推送一并补推）**；Gitee 由用户自推。用户自测路径——①对话页发一条长回复，生成中途切去知识星球/设置页再回来：本轮内容应完整出现（后台已生成完+兜底落库，回来刷新即见）②点开 HTML 块的放大查看器，点叉应一次直接回对话（不再逐层弹历史 HTML）③长按开自由复制后选中文字，气泡上应浮出「复制所选」按钮。挂账：SSE 主动重连（#28 既定口径不变）；断连兜底与客户端保存的残余竞态（#28 重试叠加时序概率极低）。
- **T43+T44 知识线两端全部落地 ✅（2026-12-06，五 commit）——「元素 → 化学 → 生化 → 细胞 → 生态」两端收官**。知识线下一步按 T45 总纲执行序逐个立项：化学（化合物库+反应可视化+对话问答，公开化合物库数据驱动，小）→ 生化（代谢通路图 KEGG/BioCyc + 通路动力学 ODE，中）→ 细胞（教学级细胞模拟，中最大最后做；「接近真实」不碰）。挂账销账：GitHub 补推挂账已全部销账 ✅（2026-12-06 T44-C3 收尾 push 成功，dff8476..4b75465 一次推完——历史挂账 f589a4a/a72a4a2/bb81fb9/8013ba4/de6917b/a72d1dc/57519c9/806e2c1 共 8 笔 + 本批 4b75465 一并补推）；Gitee 由用户自推。
- **T37 小元体验与 CC 工作目录批次（2026-12-04 18:00 开工，C1-C8 + C7 收尾
  全部落地 ✅）+ T39 普通用户范围收敛（同批最后一项）已落地 ✅**：C1-C8 八
  commit + C7 文档收尾 + T39 前后端同守 commit（has_local_access 信号单点 +
  端点 403/空清单 + 前端 fail-open 显隐），验证=后端全量 1417 绿 3 skip +
  build 绿 + E2E 17 绿 1 skip；GitHub 已同步。
  **下一步：T41/T42/自动化下线已全部落地（本批收官）。下一批=
  T43/T44 双专题待用户拍板（拍板即开工，2-3 commit/专题；知识线两端先做，
  之后按 T45 总纲序：化学 → 生化 → 细胞教学级）→
  T34-A P0 → T31 拍板 → 打包/语音/沉淀层/生产验收（挂账全局规划建议序）；
  T41 下一步=打包 exe 后随批真机验收（截屏卡直显）**
- **T36 桥接交互面完备化已全部落地（任务 #48-#52，2026-12-04）**：
  C1 协议层 + C2 桥接交互层 + C3 前端卡片/命令浮层 + C4 审批核实（零安装
  即启用）+ C5 E2E 15 绿 1 skip + live 审批验证双轮通过（同意→提交落地、
  拒绝→审计「用户拒绝」未执行）+ 决议类型错配真 bug 修复（bool→字符串
  源头映射 + 回归测试 2 项）。dsh 桥接本体随 T31 拍板开工时复用本批协议
  与组件；**下一批**：自动化用户面下线 → T34-B 桌面打磨五项
- **T33 聊天框 UI 对齐业界已全部落地（六 commit）**：待用户部署（纯后端+
  前端，无迁移）+ 真机验收——手机触屏：按住说话三档（发送/转文字进输入框
  编辑/取消）、没说话松开=取消、虚拟键盘回车发送、气泡头像+边框不铺满；
  桌面键鼠：无头像无边框（豆包/ChatGPT 形态）、中文输入法回车不误发、
  Enter 发送 Shift+Enter 换行、流式像人打字不顿不堆、长回答自动滚到底、
  追问预测出现在回答完成后。回归：VoiceCall 弹卡电话、执行窗口 exec 全宽
  （左色条保留）、委派任务卡、停止按钮立即 flush。
  挂账：语音气泡/真实音量波形/桌面按住说话/移动端回车换行
- **T34 两案待用户拍板**：A 版本对应与更新机制——P0（自替换重启加固/
  下载重试续传/首页旧链接修复）修本次实证的坑，P1（min_version 语义分离/
  判据改版本号/回退人话）治耦合；B 桌面 UI 打磨点五项（底色对比/身份行
  色点保留/深色模式走查/exec 窗口/停止按钮位）。用户本机 Agent 已手动
  拉起（v20261128 连云端正常，托盘应在右下角）
- **T35 P0+P1 已落地（2026-12-03）**：面板「Claude Code 环境」页（扫描/
  一键补全/验证 Key/打开终端/还原 + 打开终端默认方式单选）+ 托盘未装引导
  面板 + 托盘菜单合并「打开终端」智能路由（CC 就绪→原生 / 环境不完整→
  面板补全 / 无凭证→TUI 兜底，偏好可改）+ 图标单击直达终端（托盘左键=
  default 项；桌面「小元AI Agent」图标 --open-terminal 直进终端 + 快捷方式
  自愈）+ 防连点落盘统一 + spec 打包登记。**下一批**：自动化用户面下线
  （A 保能力位）→ T34-B 桌面打磨五项。挂账：dsh 建成后挂智能路由三选一
  （CC/dsh/TUI）
- **T32 候选笔记人话化已全部落地（三 commit）**：待用户部署（纯后端+
  前端，无迁移；服务器 models.json 部署前人工 review 候选区默认值）；
  部署后回归=候选区排版化笔记无裸露符号 + 配图渲染 + 频率护栏（同会话
  pending 不堆）。位图生图/视频形态挂账演进。**P3 #11 任务经验沉淀层
  本体仍挂账；T31 DeepSeek Harness 适配（plans/dsh-harness-2026-12.md）
  待用户拍板开工**
- **T30 P2-10 部署顺序**：先后端再 exe（新版 exe 声明 feature 自动生效；
  旧 exe 零感知）；熔断回滚 INTENT_ROUTER_ENABLED=0（回滚后新旧 exe 均回
  legacy）；生产部署后重跑 scripts/eval_intent_router.py 回填生产命中率
  数字
- **T38 云边安全加固挂账（2026-12-04 登记）**：个人自用阶段不动；商业化/多人
  使用立项时拍板开工（命令白名单收紧/执行沙箱/下发指令二次审计/敏感操作默认审批）
- **T39 本地 Agent 能力对普通用户不开放已落地（2026-12-04）**：普通用户=纯云端对话
  （has_local_access 信号单点 + my-code/download-exe 403 + downloads 空清单 + 前端
  fail-open 显隐），管理员零变化；部署后可用普通账号自测「全程不见本地 Agent 字样」
- GitHub 已同步至 c259552（T37-C8，一次成功）；Gitee 由用户自推（origin 远程）
- **GitHub 补推挂账（602f673 T39）**：push github develop 失败（SSL_read Connection reset errno 10054），按 2026-12-04 拍板不重试——待下次 push 一并补
- Gitee 待用户自推（origin 远程）
- P1-7 Agent View 面板交互（attach 过滤/peek/任务清单）需 Agent 在线才可
  进入执行窗口——本地测试账号无 Agent 绑定，待用户真机自测（CC 窗口 +
  自动化窗口各过一遍）
- 用户本地手机 Chrome 按 docs/acceptance-checklist.md J1-J13 自测分享
  批次（07b37c6，无迁移无 Agent 改动）→ 没问题再推拉建 → 部署后重新
  分享任一会话验证品牌回链 + 生产冒烟
- **用户重启 exe Agent（关两个开一个）→ 验证工作模式聊天恢复**
- 管理员验收：cjyuanai.cn（www 已 301）管理员登录自动带 xy_fe=next cookie
  看 next 版，对照后台「验收规范」页 18 项清单逐项过 → 后台「版本发布」
  点「验收通过 · 放量全体用户」
- 需要回退随时点「退回旧版」；每次部署后先跑生产冒烟再放量
- **T29 小程序生态已立项登记**（四决策已拍板，九项任务挂账），建议放量后开工
- 本地后端现带 RATE_LIMIT_DISABLED=1 运行（E2E 需要）——重启时保持
- 保留挂账：②剩余信封化、T9 CC 浏览器 MCP、T11 星球远期、UI 配色选项 A
