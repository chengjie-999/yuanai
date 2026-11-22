# UI 规范与自检清单（T24 从 CLAUDE.md 拆分，2026-11-22）

> 图标优先/配色分层/查看器统一/六条自检——新页面交付前逐项过。

## UI 规范（图标优先，按场景审慎适用，不搞一刀切）

- **短文字按钮保留文字**（≤4 字：发送/删除/刷新/搜索/取消/确定等）——短文字本身就是最好的图标，纯图标化会伤体验
- **字符图标/emoji 一律不用**（✕ ▶ ◀ ⚠ ● ○ ↑ ↓ 📎 📊 等字符画），替换为 `frontend/src/components/icons.tsx` 的内联 SVG（lucide 风格 stroke，零图标库）
- **图标 + 文字组合**：原「← 返回」类按钮改为 SVG 箭头 + 「返回」；按钮里混用的 emoji/字符图标换成 SVG 后保留文字
- **纯图标按钮**只用于语义广为人知的操作（上传附件、语音通话、关闭、删除行等），配悬浮提示
- **悬浮提示**：统一 `.yuan-tip`（index.css 定义，`data-tip` 属性，主题色反相气泡随明暗自适应），配 `aria-label`；原生 `title` 仅在父容器 `overflow:hidden`（侧栏/表格内）会裁剪气泡时使用
- **豁免**：标题/正文/表单标签/表格表头/营销文案等内容性文字保留；公开页（官网/登录）文字即内容，谨慎图标化；移动端无悬浮提示，关键 CTA 保留文字
- **界面文字最小化（2026-11-20 用户立规）**：用户界面尽量少放说明性文字（hint/副标题/引导小字）——能用图标表达的就图标 + `.yuan-tip` 悬浮提示，详细说明写进 docs/ 文档；界面只留必要信息。豁免：按钮短文字（≤4 字）、表单标签/表头/正文等内容性文字
- **面板入口规范（2026-10-17 用户拍板，对话中生成的面板统一此形态）**：计划/分析看板/自动化等子页面入口 = **合并框**——左侧彩色「打开面板」按钮 + 右侧明文链接（monospace，点击复制完整 URL，可直接浏览器打开）；子页面窗口（桌面浮窗可拖动+右下角缩放 / 移动全屏浮层 / 浏览器独立路由）三形态布局统一：标题栏只留「返回对话」+ 浏览器式明文地址栏（点击复制）。新增面板入口一律复用 MessageBubble 的 pageLink 合并框渲染
- **查看器统一规范（2026-11-03 用户拍板「都统一一下」定稿）**：**原则=交互统一一套组件，渲染各自最优**。① 静态视觉内容（图片/图表块/SVG 图形）**点击内容本身放大**（cursor: zoom-in + 悬浮提示），缩放一律走 `ZoomViewport`（`frontend/src/components/chat/ZoomableImage.tsx` 导出）——滚轮以光标为中心/拖拽平移/双击/移动端捏合/比例提示+重置/Esc；② SVG 类（图表/SVG 图形）放大用 `SvgZoomViewer`：SVG **直渲 DOM** + ZoomViewport + **JS 初始适配**（挂载测量 SVG 固有尺寸 → initialScale=min(90vw/宽, 85vh/高, 1)，ZoomViewport 以此为基准缩放，重置也回此值）——**不走 iframe**（独立文档事件不冒泡宿主，缩放失效）；**禁止 CSS 覆盖 SVG 尺寸**（width/height:auto!important 抹掉固有尺寸、无 viewBox 时塌缩成白块——2026-11-03 已踩坑）；直渲安全（innerHTML 注入 script 不执行）；**缩放容器必须占满全屏**（宿主 backdrop 用 `flexDirection:column` + ZoomViewport `flex:1` 高度拉伸——否则容器高度退化为内容高度，放大后上下立即撞边裁剪，「上下区域限制」2026-11-03 已踩坑）③ 交互内容（HTML 渲染块）保留「放大」按钮，iframe 注入 wheel 缩放+双击脚本（body.zoom）；④ **新增查看器一律复用 ZoomViewport/SvgZoomViewer，禁止自带缩放实现**

## UI 实现自检清单（2026-11-06 用户批评「总踩低级陷阱」后立规——新页面/新入口交付前逐项自检）

1. **flex 可滚容器禁用 `justifyContent: center`**——内容溢出时上下同时裁剪、滚不到底部（充值页按钮消失事故）。居中用子元素 `margin: '0 auto'`
2. **multipart 上传一律走 `uploadFile`/`uploadFileWithProgress`**（api/index.ts 单点）——禁止手写 FormData + fetch，禁止手动带 Content-Type（浏览器自动加 boundary，手动覆盖导致后端 form 解析失败，已踩两次）
3. **新子页面双形态注册**：App.tsx 页面级路由 + ChatPage resolvePanel 浮窗面板，两个都要注册（/chat/billing 只注册一半致 404 事故）
4. **图片放大一律复用 ZoomableImage**（ZoomViewport 统一缩放），禁止自写放大弹层
5. **可滚页面容器**：外层 `overflowY: auto` + 内容 `minHeight: 0`；flex 列布局检查父级是否给了确定高度
6. 新增端点：middleware 公开/放行白名单、main.py include、gate 登记、测试四件套同批完成
7. **老内核兼容纪律（2026-11-17 立规，微信 X5 连踩两轮）**：新代码禁用 `inset` 简写——一律显式 `top/left/right/bottom`（老内核不支持简写则定位整个失效）；视口高度禁单写 `100dvh`——CSS 双声明 `100vh` 先行 dvh 覆盖，inline style 禁单写 dvh；手机端弹层优先底部 sheet（居中弹窗已两次偏移），复用 `voiceSheetIn` 入场动画
8. **锚定弹层必查视口边缘空间（2026-11-18 任务设置弹层掉出屏幕）**：输入区/工具栏在页面底部——「锚点下方展开」= 弹层整个掉出视口，用户完全看不到。凡锚定浮层先问「目标方向空间够不够」，不够翻转方向（向上）+ `maxHeight: 视口高-边距` + `overflowY: auto` 内部滚动兜底

## 配色与设计规范（2026-10-18 用户拍板：全前端统一，应用界面不搞首页式花哨）

**分层原则**：营销页（LandingPage/登录页）可以花哨——渐变标题、神经元背景、光晕球、玻璃拟态、入场动画；**应用界面（聊天/后台/各面板/设置）一律克制**——纯色分层 + 微交互，不做渐变铺底、不做装饰动画。

**色板（全部经 `frontend/src/index.css` CSS 变量消费，新增颜色先加变量，禁止硬编码 hex）**：

| 变量 | 亮色 | 暗色 | 用途 |
|------|------|------|------|
| `--bg-primary` | #f8fafc | #0b1220 | 页面底 |
| `--bg-secondary` | #f1f5f9 | #101a2c | 侧栏/分区底 |
| `--bg-tertiary` | #e2e8f0 | #16233a | 代码块/输入框底/chip |
| `--bg-input` | #ffffff | #1b2942 | 输入框 |
| `--text-primary` | #0f172a | #e2e8f0 | 标题/正文 |
| `--text-secondary` | #475569 | #94a3b8 | 次要说明 |
| `--text-muted` | #64748b | #64748b | 占位/弱化信息 |
| `--border` / `--border-light` | #cbd5e1 / #e2e8f0 | #2b3b56 / #1f2c44 | 描边两级 |
| `--accent` / `--accent-light` | #2563eb / rgba(37,99,235,.09) | #60a5fa / rgba(96,165,250,.13) | 品牌蓝/淡底 |
| `--accent-soft` / `--accent-glow` | rgba(59,130,246,.12) / .35 | rgba(96,165,250,.14) / .30 | 强调淡底/光晕 |
| `--accent-gradient` | 135deg #3b82f6→#2563eb→#1d4ed8 | 135deg 浅蓝渐变 | 仅品牌强调点（CTA/统计数字/装饰线） |
| `--danger` / `--success` / `--warning` | #dc2626 / #16a34a / #d97706 | #f87171 / #4ade80 / #fbbf24 | 语义色 |
| `--danger-soft` / `--success-soft` / `--warning-soft` | 各语义色 10-14% 淡底 | 同左（随语义色换调） | 状态徽章底/错误横幅底 |
| `--header-bg` | #ffffff 实底 | rgba(16,26,44,.86) | 顶栏（亮色不半透明） |
| `--shadow-sm` / `--shadow-md` | rgba(15,23,42,.05) / .10 | rgba(0,0,0,.30) / .50 | 阴影两级 |

**组件规则**：
- **文字层级三档**：primary（标题正文）/ secondary（说明）/ muted（占位弱化），小字禁用更浅的灰
- **按钮**：primary=accent、danger/success=语义变量、warning=#f59e0b 深字、outline=白底 border 描边 text-primary；**暗色模式按钮底必须换深色调**（暗色 accent/danger/success 变量是浅色作文字用的，白字对比不足——index.css 已有 dark 覆盖，新增按钮照此写）；inline 样式做不了主题分支的实底按钮加 `.bg-success-solid`（已含暗色深调覆盖）
- **状态徽章/文字**：语义色一律 `var(--success/warning/danger)`（作文字色时暗色浅调正合适）；淡底用 `*-soft` 变量；admin `badge()` 助手已改 color-mix 支持传 var——**不要传硬编码 hex**
- **卡片**：亮色=白底 `#fff` + `--border-light` 描边 + `--shadow-sm`；暗色=`--bg-secondary` + `--border`；glass backdrop-filter 仅营销页
- **圆角**：小元素（按钮/输入框）6px，卡片 12–14px，chip 999px
- **动效**：应用内微交互 0.12–0.18s（hover/active）；大块入场动画（fade-up/float）仅营销页；尊重 `prefers-reduced-motion`
- **渐变只出现在**：主 CTA 按钮、统计数字文字、标题装饰线、营销页 Hero——不铺满应用界面
- **主题切换**：一切颜色经变量自适应；Canvas 类组件（NeuralBackground 等）用 MutationObserver 监听 `data-theme` 换调色板
- **豁免清单（2026-10-18 一致性清扫边界，新增色先对照本表）**：① 图表系列色板（recharts 多序列需多色区分，Dashboard/Analytics/Monitor/UserAnalytics 的 CHART_* 常量）② Agent/服务商身份色（agents.ts 各智能体识别色、ToolCallCard AGENT_LABELS、ModelSelector 服务商色）③ 吉祥物画作（Mascot）④ 营销公开页（Landing/Login/About 自含花哨样式）⑤ index.css 变量定义与暗色按钮深调覆盖本身
- **吉祥物形象定版（2026-10-22 用户拍板）**：极简「渐变核心球」，无拟人五官，单一品牌蓝渐变（亮 #60a5fa→#1d4ed8 / 暗 #93c5fd→#3b82f6）+ 光晕底座 + 呼吸核心光点 + 环绕轨道点，**以后一律用此形象**；Mascot.tsx 为唯一事实源，应用点位 = LandingPage/WelcomePage/LoginPage/NotFoundPage/favicon（public/mascot.svg）/exe+托盘图标（agent/agent_icon.ico，PIL 生成 16-256 七档，spec 已指新路径）
