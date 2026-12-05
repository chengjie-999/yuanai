# T42 自动化智能体重构——Selenium 退役，Playwright + 结构化感知融合（2026-12-04 用户立项）

**状态：✅ 已落地（2026-12-05：C1-C4 四 commit + 自动化用户面下线 A 保能力位收尾）**

## 用户定调原文

「selenium重构吧，我现在已经不用它了，看看如何融合吧」
「那些都是早期我写的，也是本项目最初的样子」（指 spiderlx 旧框架）

## 背景

上一轮调研结论（用户追问「截图给 AI 是不是笨办法」）：业界 2026 共识 = **连接器 > 结构化界面树（可访问性树）> 截图视觉兜底**；截图的正确定位是「给人看的证据」。本重构 = 自动化智能体的现代化重生——**Selenium 退役 + Playwright 底座 + 结构化感知三件套**（Playwright MCP 式 snapshot/ref），同时回答 #46「自动化智能体以什么形态回归」。

## 现状核实（2026-12-04，全部代码摸清）

| 项 | 核实结论 |
|----|----------|
| Selenium 依赖现状 | venv 有 selenium 4.41.0 但 **requirements.txt 从未登记**（历史手动装）；exe spec 有 15 行 selenium hiddenimports（2026-11-08 修的「自动化不能对话」） |
| Playwright 现状 | `playwright==1.58.0` **已在 requirements.txt**；spiderlx 已有 Playwright 原型（`auto/web/playwrightdo/`，含反检测/系统 Chrome channel="chrome"/cookie 全套）与 `anti/cookie/playwright.py` |
| Selenium 链唯一存活用户 | `spiderlx/core/browser_manager.py` → `spiderlx/auto/web/selenium/main.py`；上层 LLM 工具 = `agent/tools/selenium_tools/core.py`（10 个生命周期工具）+ `browser_info_tools.py`（3 个） |
| 小猿审核预置 | `agent/tools/selenium_tools/xiaoyuan.py`（默认禁用，C10 合规下线）+ `agent/tools/audit_tools.py`（审核知识工具）+ spiderlx xiaoyuan 业务模块——用户已不做审核 |
| 死代码 | `spiderlx/ui/*`（Streamlit 旧界面）全仓库零引用；`spiderlx/core/cdp_events.py`（CDPScreencast/cdp_bus）仅 selenium main.py 引用 |
| 必须保留的 spiderlx 部件 | `core/save/`（save_data/urls——api/v1/spider、admin/resources 在用）、`core/requests/safe_fetch`（web_search/crawl_tools/SSRF 测试在用）、`anti/cookie/core.py` + `playwright.py` |
| 测试现状 | test/ 零 selenium_tools/browser_manager 引用——删旧代码不连带测试 |
| 自动更新链路 | 与浏览器底座无关，零影响 |

## 目标

自动化智能体升级为**业界主流的结构化感知自动化**：浏览器操作走 Playwright，页面感知走可访问性树（snapshot → 按 ref 操作，不再猜坐标），截图降级为「给人看的证据 + canvas 视觉兜底」。删除全部 Selenium 与审核业务遗留，exe 不捆绑浏览器二进制（用系统 Chrome，零镜像下载问题）。

## 实施（4 commit）

### C1 Playwright 浏览器底座（spiderlx/core/browser_manager.py 换芯）

- 重写 `browser_manager` 内部为 Playwright 同步 API：chromium launch（`channel="chrome"` 系统 Chrome，反检测 init script 吸收 playwrightdo 原型 + `anti/cdp` 脚本 + `anti/ua` UA）；**接口形状保留**（start/stop/get_driver/set_browser/running/current_url/current_title/screenshot/screenshot_cdp——上层工具与调用点零改动迁移）
- 新 Playwright 浏览器包装类：website_info / open_website(code/name/url) / use_cookies / get_cookies / refresh / close——Cookie 走 `spiderlx/anti/cookie/playwright.py`（已存在）
- 线程模型：Playwright 同步 API 阻塞——沿用现状 `asyncio.to_thread` 调用链（run_automation 已是），browser_manager 自身保持锁 + 健康检查
- **删除**：`spiderlx/auto/web/selenium/`（main + xiaoyuan）、`spiderlx/anti/cookie/selenium.py`、`spiderlx/ui/`（selenium/playwright/spider_app）、`spiderlx/core/cdp_events.py`、`spiderlx/auto/web/playwrightdo/`（逻辑吸收后删原型）——删除后 grep 验证零引用

### C2 结构化感知工具三件套（新建 agent/tools/browser_tools/，删除 selenium_tools/）

- 生命周期工具重写（launch/close/status/url/refresh/cookies/screenshot 对 Playwright 底座，接口与提示词同义）
- **新增业界核心三件套**（Playwright MCP 交互范式）：
  - `browser_snapshot()` —— 页面可访问性树序列化为「角色+名称+状态+ref」文本（200-400 tokens 级）；实现首选 playwright 1.58 `ariaSnapshot()`（实施时验证 ref 支持），fallback = CDP session `Accessibility.getFullAXTree` → 交互节点筛选 + 自建 ref 映射
  - `browser_click(ref)` / `browser_type(ref, text)` —— ref → locator 精确操作（不再猜坐标）
  - `browser_wait_for(text)` —— 等文本出现/消失（替代固定 sleep）
- `take_browser_screenshot` 保留但描述降级为「给人看的证据 / canvas 无结构元素视觉兜底」
- 意图分组重写（agent/tools/__init__.py）：browser 组 + 三件套；**audit 组与 xiaoyuan 工具、audit_tools.py 删除**；monitor 组保留（mss 全屏截图 = T41 给人看 + LLM 视觉兜底）
- 文档同步：skills/automation/skill.yaml + docs/agents/automation.md 身份卡改写（「截图监控」→「结构化感知 + 截图兜底 + 人看监控」）

### C3 打包与依赖收敛

- spec（agent/yuanai_agent.spec）：删 15 行 selenium hiddenimports，登记 playwright + agent.tools.browser_tools；`channel="chrome"` → **exe 不捆绑浏览器二进制**（若无系统 Chrome 才需 fallback：PLAYWRIGHT_DOWNLOAD_HOST 走 npmmirror 国内镜像，纪律 #2）
- requirements.txt：playwright 1.58.0 已在，无新增；selenium 本未登记（venv 残留无害，不新增登记）
- `agent/tools/_registry.py`：browser_tools 入静态登记，selenium_tools/browser_info_tools/audit_tools 出

### C4 测试 + 回归 + 真机

- 新建 test_browser_tools.py（mock Playwright page：snapshot 序列化/ref 映射/click/type/wait_for + 失败降级人话）+ test_browser_manager.py（start/stop/健康检查 mock）
- 全量 pytest + 前端 build + E2E（受影响的只有 agent 侧测试）
- 打包 exe → 真机验证：托盘启动 → 「打开 xx 网站搜索 xx 并截图」走 snapshot/ref 链路 → 截图回显给人看

## 拍板点

| # | 问题 | 推荐 |
|---|------|------|
| D1 | 删除范围：spiderlx 旧 selenium 全家 + 审核预置（xiaoyuan/audit_tools）全删 vs 保留在仓库角落 | **全删**（git 历史即档案，随时可考古；仓库干净） |
| D2 | 浏览器运行时：系统 Chrome（channel="chrome"，exe 不胖、零镜像下载）vs 捆绑 Chromium（需 npmmirror 镜像 + exe +150MB） | **系统 Chrome**（spiderlx playwright 原型同款；无 Chrome 时提示安装） |
| D3 | CDP screencast 旧实现（cdp_events.py，当前零使用者）：删 vs 移植 Playwright CDP session | **删**（Playwright 原生 CDP session/video 随时可重建；T41 是 mss 全屏截图不受影响，浏览器内直播未来按需实现） |
| D4 | 审核知识工具 audit_tools.py（retrieve_annotation_spec 等，小猿审核专用）：随删 vs 保留 | **随删**（用户已不做审核；通用知识检索走共享 knowledge 工具） |

## 验证

1. 全量 pytest 无新增失败（预期减少——audit/xiaoyuan 相关用例若有随删）+ 前端 build 绿 + E2E 全绿
2. 真机验收（普通用户路径）：exe 自动化对话「打开必应搜索 xx 并截图」——LLM 走 snapshot → click ref → 结果截图回显；管理员 Agent 页「屏幕监控」卡照常（mss 独立链路）
3. 回归重点：云端直连 run_automation、@automation 委派、Cookie 登录站点、反检测站点（channel=chrome 系统 Chrome 指纹）

## 不做的事

- 不引入第三方 browser-use 类库（自建三件套对齐 Playwright MCP 协议即可，工具面 ≤6 个）
- 不动 T41（mss 全屏截图独立链路）与自动更新链路
- 不做桌面应用 UIA 自动化（Windows 非浏览器自动化，远期挂账）
- 不做真·流式直播（T41 D1 挂账项）

## 落地记录（2026-12-05）

### 实施偏差与实测结论

- **aria_snapshot 无 ref（C2 决策点实测）**：playwright 1.58 `aria_snapshot()` 签名 `(self, *, timeout=None) -> str`，输出纯文本无 ref → 走方案预留 fallback **自建 ref 映射**：JS 注入 `__pwref` 属性（文档序可见交互元素 e1..eN），click/type 走 `[__pwref="eN"]` locator（Playwright 完整 actionability 检查，比 CDP AXTree+坐标点击更可靠）；页面跳转后属性随 DOM 消失，旧 ref 自然失效报人话「请先 browser_snapshot」
- **系统 Chrome 真机验证通过**：start → 打开百度（反检测下标题正常）→ PNG/JPEG 截图正常 → 外部关页健康自愈清理 → 干净停止
- **打包**：playwright 无官方 PyInstaller hook → spec datas 加 `collect_data_files('playwright')`（node driver ~50MB 随包，零镜像下载）；hiddenimports 登记 sync_api/_generated/_impl._driver/_connection + greenlet
- **工具面**：20 个 agent 工具（16 browser + 2 cookie + 2 monitor），意图分组 browser/monitor 两键

### 自动化用户面下线（A 保能力位，与 C1-C4 同批收尾）

- **前端入口清零**：SUB_AGENTS（首页卡片/AgentPage/后台三源同删）、侧栏执行窗口只剩 CC、关系图只留 CC 节点、App.tsx 路由与 ChatPage resolvePanel 删 automation、深链 kind=automation 不切换、LandingPage 功能入口卡删除；**历史 automation 会话仍可读**（会话列表可打开，窗口只读——InputArea 输入/发送/上传全禁 + 只读提示文案）
- **后端兜底**：`@automation` 显式指定 → **410** 人话（「自动化智能体已下线（2026-12）：浏览器自动化能力已并入本机 Claude Code 终端」）；统筹委派工具移除（意图类别保留历史口径，统筹诚实回复）；身份注入删 automation
- **保留不删**：spiderlx 全链、MCP `run_automation` 工具、agent_calls 记录口径、AGENT_CONFIG.automation/senderFromTool 历史信封、AgentAutomationPage/AutomationPanel 组件（能力位）；浏览器自动化未来以「终端智能体的工具」形态回归
