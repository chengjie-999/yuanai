# T41 屏幕监控卡——自动化智能体「电脑显示监控」加到本地 Agent 页（2026-12-04 用户立项）

**状态：✅ 已落地（2026-12-05，1 commit：本机 WS 截屏通道 + 云端端点 + AgentPage 直播式截屏卡）**

## 用户立项原话

「我自动化智能体是不是有一个电脑显示的监控，看看能不能加到本地智能体页面」

## 现状核实（2026-12-04）

| 项 | 核实结论 |
|----|----------|
| 「电脑显示的监控」是什么 | `agent/tools/monitor_tools.py`——`take_screenshot(monitor)`（mss 全屏截图，JPEG 质量 70 返回 base64 数据 URL）+ `list_monitors()`（枚举显示器与尺寸）。自动化技能卡 `docs/agents/automation.md` 能力第一行即「截图监控：页面截图、定时监控」 |
| 现在谁能用它 | **只有自动化 Agent 的 LLM**——`agent/tools/__init__.py` 意图分组 "monitor" 组（关键词：截图/屏幕/显示器/screenshot 等）命中时才加载这两个工具；截图以 base64 塞回对话给模型看。**无独立用户界面**（托盘面板/网页均无入口） |
| 与浏览器自动化的「截图监控」区别 | 浏览器自动化（run_automation/`agent/tools/selenium_tools/`）截的是网页页面；本工具截的是**整块电脑屏幕**（任何窗口）——用户说的「电脑显示」即此 |
| mss 依赖 | venv 已装 mss 10.1.0，但 `requirements.txt` 未登记（需补，否则 exe 打包缺失）；mss 纯 Python（ctypes 调 Windows API），PyInstaller 经 `agent/tools/_registry.py` 已静态登记 monitor_tools 应可自动追踪 |
| 可复用通道 | T37-C1 已建 WS 请求-响应通道：云端 `_cwd_ws_call`（rid pending 队列 60s 缓存）→ 本机 `ws_client._handle_cwd` → `cwd_response`。截屏走同一通道零新基建 |

## 目标

本地 Agent 页（网页 `/agent` 的 AgentPage）新增**「屏幕监控」卡**：一键截取本机（绑定设备所在电脑）当前屏幕，回显到网页可放大查看。管理员在手机上也能看家里电脑此刻屏幕。**形态=会议直播式**（2026-12-04 用户拍板「这个界面做的跟会议直播一样，手机访问可全屏横屏」）：点开进全屏沉浸视图，手机可横屏全屏。

## 设计（1 commit，三端同构）

1. **本机**（`agent/ws_client.py`）：新增 `take_screenshot` 消息类型——handler 在线程池执行 mss grab（阻塞操作不拖消息循环）+ JPEG 压缩 + **最大宽 1280 等比缩放**（WS 载荷护栏）+ 返回 `screenshot_response`（rid 关联：{ok, image data URL, width, height, monitors, detail}）。`list_monitors` 随截图响应一并带回（前端下拉用）。注册点与 `_on_cwd_query` 同款（tray.py/main.py）
2. **云端**（`api/v1/agent/router.py`）：`POST /agent/screenshot`（body: {monitor}）——守卫 = `_require_bound_agent`（设备凭据）**+ T39 `_require_local_access`（has_local_access 双保险，截屏=屏幕全部内容敏感数据，fail-closed）**；复用 cwd 的 pending 通道（抽公共 `_ws_request` 或直用同款代码）；5s 超时；**响应不落库不缓存**（单次即焚）
3. **前端**（`AgentPage.tsx`）：「屏幕监控」卡——`hasLocalAccess && mainOnline` 才渲染；显示器下拉（默认 0=全部合并）+「立即截图」按钮（busy 态防连点）+ 图片回显（**复用 ZoomableImage 点击放大**，UI 纪律第 7 条）+ 失败人话（离线/超时/本机未启用三种文案）。T39 同口径：普通用户不可见
4. **直播形态（2026-12-04 用户补充「这个界面做的跟会议直播一样，手机访问可全屏横屏」）**：截屏卡点击放大后进**全屏直播式视图**——深色沉浸背景（会议直播惯例）+ 截图居中按容器等比自适应 + 底部控制条（显示器切换/重新截图/退出全屏）+ 顶部状态条（截图时间/设备名/分辨率）。**手机访问：支持全屏横屏**（Fullscreen API + 移动端横屏 CSS——viewBox 式等比适配，业界同款为视频直播全屏）；桌面全屏（F11 语义）+ 双击截图切换全屏双入口。回显图片放大复用 ZoomableImage 口径，全屏容器为新组件（不塞进卡片内嵌缩放）

## 拍板点

| # | 问题 | 推荐 |
|---|------|------|
| D1 | 触发方式：手动「立即截图」单张 vs 可选自动刷新（全屏视图内间隔下拉 关/5s/10s/30s 轮询截图，直播观感）vs 真·流式（持续帧流 WebRTC，高复杂度） | **手动 + 可选自动刷新**（轮询截图复用同一通道零新基建，直播观感达成；真·流式挂账） |
| D2 | 多显示器：下拉选择 vs 只截主屏 | **下拉选择**（list_monitors 现成，边际成本低） |
| D3 | 截图保留：单次即焚 vs 落库回看历史 | **单次即焚**（截屏敏感，不落库不缓存；历史回看挂账） |

## 验证

1. `test_ws_client_screenshot`（本机 handler：mock mss 回固定图/失败降级 detail/线程不阻塞）+ `test_agent_screenshot_api`（云端端点：401 未登录/403 无权限/在线回图/离线超时人话）
2. E2E 或假桥接：AgentPage 截屏卡点击 → 固定图片回显 → 放大 → 全屏直播视图（深色背景/控制条/退出）
3. 真机验收（普通用户路径）：管理员登录 → 本机 Agent 页 → 屏幕监控 → 立即截图 → 看到本机屏幕 → 点开全屏；手机 Chrome 访问同页 → 截屏 → 全屏横屏（旋转手机验证）
4. 回归：全量 pytest + build + E2E

## 不做的事

- 定时自动监控/截图历史回看（挂账，D1/D3 拍板可演进）
- 远程操控（只看不控）
- 普通用户可见（T39 口径：截屏只对设备绑定/管理员开放）
- 与 #46 自动化用户面下线的关系：方向一致——本卡把「截图监控」从自动化 LLM 专属能力提为**用户可直控的独立工具形态**（能力位保留回归路线），不依赖自动化 Agent 是否在线
