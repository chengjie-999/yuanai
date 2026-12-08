# 笔记编辑器升级——CodeMirror 6 换芯（2026-12-08 立项）

> **立项背景**：2026-12-08 用户拍板「万兴可以不用，我现在就不怎么用了，我担心的就是本项目现在的能力，写笔记的体验会很初级」→「go」。编辑器是知识星球「活编辑层」最后一块短板（双链渲染/反向链接/AI 字段/候选沉淀均已落地，唯编辑面还是 textarea+预览切换）。本方案按 CLAUDE.md #13 调研先行，拍板点已按业界推荐直接执行。

## 一、现状与缺口

- 现状：`NoteEditor.tsx` = textarea + 预览切换（注释自认「项目无 markdown 编辑器，textarea 足够」），`[[wiki]]` 只能靠按钮插入，无图片粘贴，移动端同体验。
- 使用面：仅 `PlanetReader.tsx` 一处（单点替换）。存储=纯 markdown 文本，渲染管道=`DiagramMdContent`（含 mermaid/svg/html 直渲、wiki 芯片、ZoomableImage）——**换芯不动存储与渲染，边界清晰**。

## 二、业界基准对照（2026-12-08 调研）

| 路线 | 代表 | 2026 结论 |
|---|---|---|
| markdown 原文权威 + 实时装饰渲染 | **CodeMirror 6**（Obsidian 同款） | 业界标杆路线；2026-11 有团队从 Vditor 迁过来（粘贴自动补围栏、发布与编辑格式不一致等痛点） |
| 官方 Markdown 扩展的块编辑器 | TipTap 3（2025-10 官方收编 Markdown） | 2026 多个团队最终选型流向；块编辑器形态，重 |
| React 官方绑定 + 插件化 | Milkdown | 适合自定义语法，但需自组装主题/工具栏、有日语 IME 光标漂移报告 |
| 开箱即用 Typora 式三模式 | Vditor | 功能最全但无官方 React（胶水层）、样式整合靠覆盖 hack、包体最重（解包 23.6MB） |

**安全/边界共识**：编辑器=纯前端组件，不碰后端；图片走项目「图片单点」=聊天同款 `compressImage`（base64 data URL 内嵌，1024px/0.7 压缩——项目无图片文件服务器，`uploadFile` 不适用）；样式一律 CSS 变量（#7）；图标一律内联 SVG（零图标库）。

## 三、拍板点（按业界推荐执行）

- **D1 选型** = **CodeMirror 6 + `@uiw/react-codemirror`**（React 官方封装，npmmirror 已验证可达 4.25.14；`@codemirror/lang-markdown` 6.5.3）——理由：markdown 原文权威（Obsidian 同款、格式零转换零丢失）、纯文本编辑对中文 IME 零风险、autocomplete 一等公民（`[[双链]]`补全）、样式完全可控走 CSS 变量。
- **D2 编辑形态** = 实时装饰渲染（inline：粗体/斜体/删除线/行内代码/链接/wiki 芯片/图片；块级：标题样式/列表/引用/代码块着色），与 Obsidian 编辑态同构；**保留预览模式**（DiagramMdContent 全渲染，mermaid/图表/HTML 直渲不变）。
- **D3 双链补全** = 输入 `[[` 弹补全列表（`wikiTitles` 已传入）+ 末尾「创建新笔记」项（复用 `onWikiCreate`）——Obsidian 手感灵魂。
- **D4 图片粘贴** = 粘贴/拖入图片走 `compressImage`（聊天同款图片单点）→ 插入 `![图片](dataUrl)`；预览仍走 ZoomableImage 放大。
- **D5 移动端** = 同组件；工具栏做两态（桌面顶部行 / 窄屏底部精简行），不引第三方 UI。
- **挂账（后置）**：AI 辅助写作（改写/扩写/总结，Notion 行内 AI 区块形态）——涉及 AI 成本与调用护栏，另立项。

## 四、实施计划

- C1 依赖：`@uiw/react-codemirror` + `@codemirror/lang-markdown`（npmmirror 已验证；安装后 freeze diff 检查漂移）
- C2 NoteEditor 换芯：CM6 实例 + markdown 语言 + 装饰器模块（纯函数独立文件，可单测：粗体/斜体/标题/wiki/列表/引用装饰范围计算）+ 自定义工具栏（内联 SVG：加粗/斜体/标题/列表/代码/引用/链接/wiki 链接/图片/预览切换/保存/取消）+ 深色主题走 CSS 变量
- C3 `[[wiki]]` 补全：`@codemirror/autocomplete` 按 `[[` 触发，源=wikiTitles，插入后调用 onWikiLink
- C4 图片粘贴：editor DOM 粘贴/拖入事件 → File → compressImage → 插入 markdown
- C5 移动端适配：窄屏工具栏布局
- C6 测试文档：tsc/build + **E2E 断言**（项目无前端单测基建，装饰逻辑走 E2E DOM 断言验证，T19）+ **E2E 全量（c8 真实 LLM 按峰谷纪律 18:35 空闲时段跑）** + features/lessons/方案状态/看板/交接单同步

## 五、状态

✅ **已完成（2026-12-08）**：C1-C6 全部落地——C1 依赖（npmmirror 安装，freeze diff 无漂移）/ C2 换芯（装饰渲染+工具栏+预览保留）/ C3 [[wiki]] 补全 / C4 图片粘贴（compressImage 单点）/ C5 移动端 / C6 测试文档。验证：T19 单条绿 + 前端 tsc/build 绿 + **E2E 全量 20 绿 1 skip（92.30s，18:35 空闲时段执行）**。

**T19 调试实录（2026-12-08，四个连环坑，已全部修复）**：
1. **补全 from 语义**（根因）：CM6 对话框用 `sliceDoc(from, to)` 作 FuzzyMatcher pattern 过滤选项——`from` 必须指向 `[[` 之后（查询文本），含 `[[` 会导致 pattern="[["、选项全被滤光 → 0 选项 → 补全自杀（status 50ms 内归 null，最小复现纯 CM6 确认）。`validFor` 只针对查询段。
2. **extensions 引用稳定性**：父组件内联回调每渲染换身份 → extensions 数组重建 → reconfigure → 活跃补全被杀。修复=补全源只建一次，props 走 ref 读最新值。
3. **basicSetup 内联对象**：@uiw/react-codemirror 重配置 effect 依赖 defaultBasicSetup——JSX 内联对象每键入换身份 → 每次键入 reconfigure。修复=模块级常量。
4. **斜体正则跨 `**` 边界**：`**粗体**和*斜体*` 中 `*和*` 误匹配抢走斜体开头星遮蔽真匹配。修复=内容最少 2 字（装饰层取舍，单字斜体不渲染）。
5. 附带修复：closeBrackets 自动补 `]]` 与补全 apply 双尾（`[[名]]]]`）→ apply 吞掉尾随 `]]`；保存反馈「已保存」编辑态不可见（既有缺陷）→ 编辑态顶部渲染。

> **峰谷口径修正（2026-12-08）**：初按 2025-02-26 旧公告（00:30–08:30 夜间错峰）排 0:35，经核实该规则已于 2025-09-05 取消。现行官方峰谷价（2026-08-17 起）：高峰=工作日 9:00–12:00、14:00–18:00；**其余全部时间空闲半价**（含工作日 18:00 后/午休/周末/法定节假日全天）。故 E2E 排 18:35 即可。
