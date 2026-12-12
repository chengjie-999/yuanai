# 升级策略审查与执行（2026-12-12）

**来源**：2026-12-11 用户指令「趁着全面审查过，看看功能还有什么可以升级的，升级策略审查。框架使用度，之前只扩展了 react 和 fastapi 吧，其他的呢」；2026-12-12 追加「审查完直接执行吧，不要找我确认了」——**拍板点：审查完成即直接执行升级，不逐项确认**（方案文件仍留档备查）。

## 一、全栈框架使用度盘点（2026-12-12 实测）

| 层 | 框架/库 | 现版本 | 最新 | 使用度/结论 |
|---|---|---|---|---|
| 前端构建 | vite | 4.5.14 | 8.4.2（→ **7.3.8 定版**） | 落后 4 个大版本；配置极简全兼容 → **升级**。**执行中实测 vite 8 间歇死亡**（Windows 无错误输出 exit 127，纯 HTTP/单浏览器不死、E2E 高负载随机死，三次复现）→ 降级 vite 7.3.8（rollup 4 稳定线）+ plugin-react 5.2.0；React 19/TS 5.9 收益保留。**补测修正：vite 7 dev 在 slow 用例（真实 LLM/SSE 流）负载下同样间歇死亡（slow 连刷三复现）——与 rolldown 无关，是 vite 7 dev 中间件+代理流问题（vite 4 无此问题）。E2E 定版改跑 `vite preview` 静态服务（三连全绿不死）；dev 服务器仅供交互开发** |
| 前端编译器 | typescript | 5.6.2 | 7.0.2（原生版） | 5.9.3 为 5.x 末版；TS7 刚发布生态未跟上 → **升 5.9.3**，TS7 观望 |
| 前端 UI 框架 | react / react-dom | 18.3.1 | 19.3.1 | 落后 1 个大版本；grep 无 forwardRef/defaultProps/旧 ReactDOM/裸 useRef 雷点 → **升级** |
| 前端插件 | @vitejs/plugin-react | 4.7.0 | 6.3.1（→ **5.2.0 定版**） | 6.x 锁 vite ^8；随 vite 定版 5.2.0（peer 支持 vite 7） |
| 前端路由 | react-router-dom | 7.18 | 7.18.7 | **已是当前最新**，不动 |
| 前端 lint | eslint / typescript-eslint | 9 / 8.75 | 10.16 / 8.75 | eslint 10 需配置迁移、收益低 → 下批 |
| 后端框架 | fastapi | 0.136.1 | 最新线 | 版本新；使用度=297 端点仅 4 个 response_model → Top 7 挂账下批 |
| 后端 ASGI | uvicorn / starlette | 0.46 / 1.0.0 | 当前 | 版本新，不动 |
| 后端 ORM | SQLAlchemy | 2.0.48 | 当前 | 引擎 2.0，但 **0 文件用 Mapped[]/mapped_column**（全量 Column 经典风格，2.0 仍全支持）→ typed 迁移=远期机械重构 C 级 |
| 后端缓存/队列 | redis | 7.4 | 当前 | 8+ 文件在用（聊天候选/记忆整理/数据/验证码），版本新不动 |
| 向量库 | pymilvus | 2.6.14 | 当前 | 2 文件（rag），不动 |
| Agent LLM 编排 | langchain / langgraph | 1.2.13 / 1.1.3 | — | 3 文件（lc.py/orchestrator/automation）深度用 graph+checkpoint；该生态小版本破坏性改动频发 → **维持现版本，半年一检** |
| 本地 TUI | textual | 8.2.8 | 当前 | 1 文件（textual_ui.py），不动 |
| 本地 MCP | mcp | 2.3.0 | 当前 | 1 文件（mcp_server.py），不动 |
| 配置 | pydantic-settings | 2.13.1 | 当前 | **settings.py 是 862 行手写模块（0 处 BaseSettings）** → fail-fast 重构=下批 Top 5 |
| **运行时** | **python（本地+云端镜像）** | **3.10.11** | 3.12/3.13 | **3.10 已于 2026-10 EOL**（合规类）；代码无 distutils/imp 残留 → **镜像升 3.12**（部署由用户执行） |

## 二、执行批次

### 批次 A（本次直接执行）
- **A1 前端工具链**：react/react-dom →19.3.1、@types/react(+dom) →19、vite →8.4.2、@vitejs/plugin-react →6.3.1、typescript →5.9.3。验证=tsc + build + E2E 全绿
- **A2 vendor 分包**（T66 Top 10）：vite manualChunks 拆 react 核心 / 图表（recharts+mermaid+katex）/ codemirror
- **A3 ErrorBoundary**（T66 Top 10）：App 顶层错误边界，失败可感知纪律
- **A4 ETag/304**（T66 Top 10）：agent_docs.py 加 If-None-Match 条件请求（爬虫省钱、省带宽）
- **A5 运行时合规**：Dockerfile.backend `python:3.10-slim` → `python:3.12-slim`（3.10 EOL；已 grep 无 distutils/imp）——**部署由用户执行**
- **A6 E2E 稳定面切换**（执行期新增）：vite dev 在 slow 用例负载下间歇死亡 → E2E 改跑 `vite preview`（`preview.proxy` 独立配置 + E2E_BASE 默认 4173）

### 批次 B（下批，已登记）
T66 Top 5（请求模型加固 + settings.py → BaseSettings fail-fast，862 行重构）/ Top 6（上传流式落盘，300MB 全量进内存）/ Top 7（热点端点 response_model+status_code）/ Top 8（HTTPBearer+OpenAPI 元数据）/ Top 9（TanStack Query 统一 27 处轮询）/ eslint 10 迁移。

### 批次 C（远期/观望，判定不做或缓做）
- SQLAlchemy 2.0 typed 风格全量迁移（0→N 文件机械重构，2.0 经典风格仍受支持，无功能收益）
- TS 7.0.2 原生编译器（刚发布，typescript-eslint 生态未跟上，半年后复查）
- langchain/langgraph 升级（破坏性改动频发，半年一检）
- React 19 曾于 T66 判「不建议现在做」——本次复核**推翻**：无 legacy API 使用、tsc+build+E2E 三重验证兜底，且用户点名「之前只扩展了 react」要求实升。

## 三、执行记录（2026-12-12 当日执行）

### 批次 A 结果
- **A1 前端工具链**：react/react-dom 19.3.1 + @types/react 19.3.3 + TS 5.9.3 ✅；vite 定版 7.3.8（8.4.2 间歇死亡降级，见盘点表证据）+ plugin-react 5.2.0 ✅。React 19 兼容修复：全局 JSX 命名空间已移除 → ScreenMonitor/TodoListCard 显式 `import type { JSX } from 'react'`（tsc -b 全绿零其他错误）
- **A2 vendor 分包** ✅：manualChunks 四组（react-vendor/charts-vendor/editor-vendor/markdown-vendor），build 绿（mermaid/elk 大块仍超 500k 属库本身体积，警告已知）。**收尾复查发现分包配置未落盘（vite.config.ts 无 manualChunks）——已补写并重新 build 验证**（chunks 实际产出确认）
- **A3 ErrorBoundary** ✅：公开路由段（AppInner）补边界 + 重试改 location.reload（清状态重渲同一坏树=死循环）；AppLayout 段原本就有
- **A4 ETag/304** ✅：agent_docs.py sha1 强 ETag + no-cache（no-store 换 no-cache 使条件请求生效）+ 鉴权先于 304；测试 +1（test_etag_conditional_304，含凭据文档 403 优先级断言），test_agent_docs 10 绿
- **A5 Python 镜像** ✅：Dockerfile.backend `python:3.10-slim` → `python:3.12-slim`（代码无 distutils/imp 已证）；**部署由用户执行**
- **A6（执行期新增）E2E 稳定面切换** ✅：vite dev 在 slow 用例负载下间歇死亡 → E2E 改跑 `vite preview`（config 加 `preview.proxy`，与 server.proxy 同口径；测试默认 E2E_BASE=4173，dev 模式可用 E2E_BASE=5173 显式跑）。**preview 三连全绿 21P 1S**

### 执行期顺手修复（E2E 暴露）
- **test_account_switch 移动端流挂**：根因=#36 微信式输入模型（触屏空输入渲染按住条非 textarea）落地后未更新全量 E2E 的移动端 textarea 等待——`_login_page`/`_account_switch_flow` 改按视口等按住条（T11 同口径）
- **test_admin_acceptance_and_release_pages 时序偶发**：「放量」按钮版本数据异步拉取，全量跑后端繁忙迟到 → 即时 count 改 wait_for（测试意图不变）
- **hold_to_talk 全量跑间歇挂 + 4 连挂级联**：模块级共享 context 上注触屏 cookie，用例中途失败不还原 → 后续桌面用例全等 textarea 级联挂（「多个挂」实为一个挂的污染）。修复=try/finally 兜底还原（clear_cookies + reload 回桌面）+ 点按住条切键盘重试 3 次（重渲吞点击）+ 登录卡 /login 幂等重点一次（高负载登录响应偶发 >20s）。已入 lessons #68
- **E2E 环境教训**：①后台 dev 服务器启动命令带 `| head` 管道会中途杀死长驻服务（两次全量跑对空气）②后台任务继承主 shell cwd——起 npm 服务必须显式 `cd frontend &&`，否则 ENOENT 假死且 exit 127 与 vite 死亡同签名（lessons #64/#69）

### 验证口径
- tsc -b ✅ / vite build ✅（26-32s，四组 vendor chunk 实际产出）/ test_agent_docs 10 绿 ✅ / 全量 pytest **1704 绿 2 skip** ✅
- E2E：**preview 稳定面三连全绿 21P 1S** ✅（dev 面因 vite 7 dev 间歇死亡弃用，见盘点表；dev 面修复前的历史绿记录不再作为口径）
- React 19 已知警告：渲染组件内嵌 `<script>`（Mermaid/KaTeX 路径既有行为，19 起 console.error 级）——**挂账**：排查注入点改为 template 语义或延后渲染

### 挂账
- vite dev 服务器（7/8 同签名）在 LLM/SSE 负载下间歇死亡：dev 中间件/HMR 与代理流交互问题，Windows 专属、零输出难定位——E2E 已绕开（preview），dev 仅供交互开发；半年后复查 vite 8+rolldown 时一并验证
- TS 7.0.2 原生编译器：等 typescript-eslint 生态跟上后复查
- 批次 B/C 维持原登记不变
