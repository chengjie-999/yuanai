# 每周全面审查（2026-12-09 用户立规）

> 用户原话：「再定个规矩吧，每周进行依次全面审查排查重复、bug跟合规情况」。执行节奏：**每周一次，定档每周六**（2026-12-12 用户拍板「以后就定在每周六了」；周六会话开始时先跑清单再开工），结果登记到文末执行记录表。

## 审查清单（六类）

### 1. 重复代码

- 新写功能先 grep 既有组件/hook/工具（立规「先查可复用代码」，教训：查看器三合一）
- 前端组件目录 + 后端 router/工具注册表通读，发现相似实现 → 合并或登记保留理由
- 跨端重复（web/手机双份逻辑）抽查

### 2. Bug 排查

- 全量 pytest + E2E 全量 + 前端 tsc/build 三绿
- 看板「挂账」列扫尾（欠账是否可销账）
- docs/lessons.md 最新教训回查（是否需修复回填旧代码）
- 数据卫生：测试残留（testclient 类 visit_log 残留、冒烟数据未清理）
- **计数核实（lesson #57，2026-12-12 首跑补）**：工具数 `load_tools_for`/`load_agent_tools` 现跑现数、后台 Tab 数 grep NAV_GROUPS、模型名 grep `_DEFAULT_AGENT_MODEL_MAP`、T22 白名单 grep 端点实现——文档硬计数一律对照代码实测
- **二进制文件筛查（lesson #58，2026-12-12 首跑补）**：`git ls-files` 交叉 NUL 字节——git 把含 NUL 的源码当 binary，diff/审查全盲区

### 3. 合规

- **单事实源漂移**：CLAUDE.md / README / docs/features.md / llms.txt / 智能体身份卡与代码实际比对（改功能同步改文档纪律）
- **权限口径**：端点守卫复查——T39/T55 本地能力口径、T22 白名单查表、`_require_bound_agent` / `_check_identity` 前置检查、admin 端点角色守卫
- **安全基线**：wss 强制、审批 fail-closed、敏感词库分级、上传白名单、路径穿越防护、SQL LIKE 通配转义、金额口径单点（`get_user_balance`）
- **依赖漂移**：pip freeze 与 requirements diff、npm 依赖新增登记、国内镜像（清华/阿里云/npmmirror）可用性抽查

### 4. UI 自检

- CLAUDE.md UI 六条：图标内联 SVG 零图标库 / 颜色 CSS 变量禁硬编码 / 文字最小化 / 图片放大复用 ZoomableImage / 上传走 uploadFile 单点 / 新页面 App.tsx 路由 + resolvePanel 双形态注册
- 双端一致性抽查（T40 口径：功能一致、操作方式按端适配）
- 业界基准对照（豆包/ChatGPT/微信基准表，不自创形态）

### 5. 测试覆盖盲区

- 本周新增功能是否有测试（后端 pytest + 前端 E2E 行为/布局断言）
- 高风险功能（财务/权限/数据）是否过「实现→测试→build→再 bug 审查」四段
- E2E 偶发红趋势（稳定性口径）

### 6. 文档一致性

- 方案状态段 / 看板 / 交接单三处一致
- docs/acceptance/ 分版本清单是否过期（部署验收口径；T63 起按批次文件，后台状态徽章动态算）

## 执行记录

| 周次 | 日期 | 结果摘要 |
|------|------|----------|
| 2026-12-08 当周 | 2026-12-09 | 立规日。基础项已随 T56/T57/T58 批次完成：全量 pytest 1607 绿 3 skip + E2E 19 绿 2 skip + tsc/build 绿；完整六类清单自下周起逐项执行并登记 |
| 2026-12-12 当周 | 2026-12-12 | **首跑完整六类清单**（详见文末挂账表）。①重复代码：三代理报告 11 项按收益排序，top1=VoiceCall↔useHoldToTalk 合并（入 #36 批次）；已立即处置：删死代码 ModelSelector.tsx / agent/audit（T42 退役零引用）/ agent/tools/selenium_tools（退役空壳）+ [htalk-debug] 日志 + @volcengine/rtc 死依赖；TableChart 复查为活代码（MarkdownContent lazy 引用）不删。②Bug：全量 pytest 1698 绿（3 fail 2 error 单跑全绿=测试隔离互踢，挂账）；配对测试 17 绿（新增一次性消费回归锁 ×2）；jobs/pairing/job_poller 43 绿；前端 tsc+build 绿；E2E 跑法见挂账。③合规：【高】pair_code 永久保留→一次性消费+绑定窗口爆破计数；wss 护栏下沉 `_http_base`/AgentJobClient（托盘自动覆盖）；LIKE 通配转义；/auth/cost 走 get_user_balance 单点；文档漂移 13 处修复（orchestrator/automation/claude_code 三卡、CLAUDE.md T22 白名单、README jobs/pairing/Tab 22 个/ws://、architecture 模型名+工具数+目录、features 工具数、backend-conventions ws://+开关清单、ModelsTab 退役标签）。④UI：AI 松散修复（容器禁 pre-wrap + p/li 作用域恢复）DOM 实测 31px→4px；Mascot SMIL `animate=isLast` + reduced-motion 一票否决；用户气泡 E2E 几何回归锁。⑤覆盖盲区：E2E 两偶发红修复（todo_card 锚 `.todo-card`、user_bubble_align 发消息竞速）；配对安全回归锁 ×2。⑥文档：lessons.md 新增 #56-61 六条教训、本执行记录表登记。 |
| 2026-12-12 当周 | 2026-12-12 | **二跑——覆盖 T67/#36 增量**（首跑后新增的 6 commit 批次）。①重复代码：vite.config.ts server/preview 双份代理合并共享 `apiProxy`；E2E 输入等待选择器三处重复合并 `_input_ready_selector(viewport)` 助手。②Bug：三绿——全量 pytest 1704 绿 3 skip + E2E preview 20 绿 2 skip + tsc/build 双绿（四组 vendor chunk 产出确认）；挂账扫尾无新增；lessons #65/#68/#69 已录。③合规四查：依赖漂移（npm npmmirror ✓、lockfile 零外网 ✓）、单事实源（docs 无过期 vite/python:3.10 提法 ✓、features.md #36 最新口径 ✓）、权限（agent_docs 白名单查表防穿越 + 凭据文档 403 先于 304 ✓）、安全基线无新增。④UI：ErrorBoundary 合规（CSS 变量/role=alert/无 emoji）；#36 输入文件无 emoji；发现存量 `#fff` 硬编码 74 处（徽章/角标白字）→ 挂账。⑤覆盖盲区：A3 ErrorBoundary 无组件级单测（前端无组件测试基建）→ 挂账；A6 preview 稳定面由 E2E 三连绿覆盖 ✓。⑥文档：补建 docs/acceptance/2026-12-12-upgrade-batch.md（T67+#36 验收清单）；workflow.md ③ preview 口径已同步。 |

## 挂账表（2026-12-12 首跑登记）

| 挂账项 | 来源 | 方向 |
|--------|------|------|
| 全量 pytest 单进程互踢：共享 `__test_api_user__` 认证会话被 Redis max-5-sessions 踢下线，3 fail 2 error 均单跑全绿（lesson #61） | ②Bug | 测试套件按用户池分派，或测试环境放宽会话上限；临时口径=E2E 单独跑、红先单跑复验 |
| 重复代码 11 项排序清单 | ①重复 | top1=VoiceCall↔useHoldToTalk 合并随 #36 批次落地；其余按收益排期执行 |
| UI 挂账（按住说话 idle 状态提示不可见、手机输入交互未按「点=键盘/长按=语音/侧滑=编辑」规格） | ④UI | #35/#36 批次 |
| 用户反馈「气泡/松散」=生产版本滞后于修复提交 | ④UI | 本批修复待部署验收（部署由用户执行） |
| retrieve_planet_knowledge 部署 Agent 仍直连本机 DB/Milvus（features.md 已有登记） | ②Bug | 改走 HTTP（与 retrieve_knowledge 同口径） |
| 前端存量 `#fff` 硬编码 74 处（徽章/角标白字，多数在 admin/，二跑发现） | ④UI | 统一补 on-* 文字色变量后批量修；收益低，攒批处理 |
| ErrorBoundary 无组件级单测（前端组件测试基建缺失，二跑发现） | ⑤覆盖 | 引入 vitest+RTL 时补；现行口径=tsc+build+E2E 覆盖 |
