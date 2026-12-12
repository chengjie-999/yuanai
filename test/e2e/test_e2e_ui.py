# -*- coding: utf-8 -*-
"""前端 UI 行为 E2E（2026-11-28 用户拍板「自动化」——替代人工本地测试的
常规回归部分）。Playwright + 系统 Edge（channel='msedge' 零下载，下载源
纪律）。

前置：后端 8000 + 前端 preview 4173（默认 E2E_BASE；Agent 可选）。
跑法：cd frontend && npm run build && npm run preview   # 稳定面，跑前必 build
      pytest test/e2e -m e2e -v
为何是 preview 而非 dev：vite 7 dev 服务器在 slow 用例（真实 LLM/SSE 流经
代理）负载下间歇死亡（exit 127 零输出，三次复现；vite 8 同签名）——
preview 静态服务无 HMR/优化器面且更接近生产，实测三连全绿不死。
dev 模式仍可跑：E2E_BASE=http://localhost:5173（交互调试用）。
限流：后端需带 RATE_LIMIT_DISABLED=1 启动（官方预留的 pytest 豁免开关，
见 api/v1/ratelimit.py）——本机所有流量共享 127.0.0.1 一个 60次/分限流桶
（浏览器+本地 Agent 轮询+套件），不开豁免 9 用例必 429。
标记说明：慢用例（真实 LLM 对话）标 slow，可 -m "e2e and not slow" 跳过。
看浏览器执行：E2E_HEADLESS=0 pytest test/e2e -m e2e -v（弹出真实窗口）。
覆盖：登录/顶栏入口/设置持久化/知识星球/后台验收与版本发布/空态推荐/
重新生成按钮/工作台入口/手机视口基础布局/按住说话浮层生命周期与取消/
直接命令回答不空白/拿全后重放（done 后内容才出现）/
账号切换/笔记编辑器 CM6（T51 装饰渲染·[[ 补全·预览·保存，无真实 LLM）。

架构教训（2026-11-28 首跑 9 连败后实测定版）：
① 登录按钮文本带字距空格「登  录」，textContent 匹配 '登录' 必失败——按类名 .login-btn 点；
② 只勾协议 checkbox（label 含「我已阅读并同意」定位）——点「记住我」会取消勾选，
   token 进 sessionStorage，整页跳转后丢登录态（后台页 401）；
③ 每个账号全程只登录一次（module 级共享 page），导航用页面链接 SPA 内跳——
   整页 goto 一次触发 10+ 次 API，9 用例各自登录实测第 3 次登录即撞 60次/分
   全局限流 429，ChatPage 崩 ErrorBoundary。
④ 顶栏更新公告条（AnnouncementBar）文案是管理员动态内容，DOM 在 nav 之前——
   text=对话/知识星球 等裸文本定位会先命中公告（T46 实测：公告提「对话」二字
   即把 T5 点进公告死链，后续 T6/T17 级联失败）。导航点击一律用
   a[href="/chat"]、a[href="/chat/planet"]、a[href="/chat/settings"] 锚定。
"""
import os
import queue
import secrets
import threading
import time
import asyncio

import pytest

pytestmark = [pytest.mark.e2e]

BASE = os.getenv("E2E_BASE", "http://localhost:4173")  # preview 稳定面（见头部跑法）
TEST_USER = os.getenv("E2E_USER", "__test_api_user__")
TEST_PASS = os.getenv("E2E_PASS", "test1234")
ADMIN_USER = os.getenv("E2E_ADMIN", "__rel_admin__")
HEADLESS = os.getenv("E2E_HEADLESS", "1") != "0"


def _input_ready_selector(viewport):
    """#36 微信式输入模型：触屏+空输入渲染按住说话条而非 textarea——
    触屏等按住条、桌面等 textarea（登录/切号/用例等待共用同一口径）。"""
    return 'button[aria-label="按住说话"]' if viewport else "textarea"


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        # 假麦克风：本机未必有音频输入设备，且 T11 按住说话需 getUserMedia
        # 直接通过（假 UI 自动授权 + 假设备提供音轨）。只影响媒体流，其余用例无感。
        b = p.chromium.launch(channel="msedge", headless=HEADLESS,
                              args=["--use-fake-device-for-media-stream",
                                    "--use-fake-ui-for-media-stream"])
        yield b
        b.close()


def _login_page(browser, user, pwd, viewport=None):
    """登录并落主对话（返回 context + page）。每个账号全程只登录一次——
    见模块注释③限流坑；坑①②的规避写死在实现里。
    viewport 传 dict 时创建移动端 context（is_mobile + has_touch，390 触屏口径），
    否则桌面 1280。"""
    ctx = browser.new_context(viewport=viewport or {"width": 1280, "height": 900},
                              is_mobile=bool(viewport), has_touch=bool(viewport))
    pg = ctx.new_page()
    pg.set_default_timeout(15000)
    pg.goto(f"{BASE}/login")
    pg.fill('input[placeholder="用户名"]', user)
    pg.fill('input[placeholder="密码"]', pwd)
    # 协议 checkbox 是 display:none 的 React 受控组件，DOM click 触发 onChange
    pg.evaluate("""() => {
      const labels = Array.from(document.querySelectorAll('label'));
      const agree = labels.find(l => l.textContent.includes('我已阅读并同意'));
      const cb = agree && agree.querySelector('input[type=checkbox]');
      if (cb && !cb.checked) cb.click();
    }""")
    pg.locator(".login-btn").click()
    _ready = _input_ready_selector(viewport)
    from playwright.sync_api import TimeoutError as PWTimeout
    try:
        pg.wait_for_selector(_ready, state="visible", timeout=20000)
    except PWTimeout:
        # 全量套件高负载下登录响应偶发 >20s：仍停在登录页则再点一次
        # （登录幂等；只在真的卡住时兜底，正常路径零开销）
        if pg.url.rstrip("/").endswith("/login"):
            pg.locator(".login-btn").click()
            pg.wait_for_selector(_ready, state="visible", timeout=20000)
        else:
            raise
    return ctx, pg


@pytest.fixture(scope="module")
def user_page(browser):
    ctx, pg = _login_page(browser, TEST_USER, TEST_PASS)
    yield pg
    ctx.close()


@pytest.fixture(scope="module")
def admin_page(browser):
    ctx, pg = _login_page(browser, ADMIN_USER, TEST_PASS)
    yield pg
    ctx.close()


def test_login_lands_chat(user_page):
    """T1 登录 → 落主对话（顶栏/输入区可见）"""
    assert user_page.locator("textarea").count() >= 1  # 聊天输入框
    assert user_page.locator("text=小元AI").count() >= 1  # 品牌


def test_topbar_entries(user_page):
    """T2 顶栏：自动朗读喇叭在、主题切换按钮无（AI 自主拍板）、知识星球入口在"""
    assert user_page.locator('button[aria-label*="自动朗读"]').count() >= 1
    assert user_page.locator('button[aria-label*="切换亮色"], button[aria-label*="切换暗色"]').count() == 0
    assert user_page.locator('a[href="/chat/planet"]').count() >= 1


def test_autoread_toggle_persists(user_page):
    """T3 设置开关持久化：切自动朗读 → 刷新 → 状态保持（SPA 导航进设置）"""
    user_page.locator('a[href="/chat/settings"]').first.click()
    user_page.wait_for_selector('button[role="switch"]', timeout=10000)
    sw = user_page.locator('button[role="switch"]').first
    before = sw.get_attribute("aria-checked")
    sw.click()
    user_page.reload()
    sw2 = user_page.locator('button[role="switch"]').first
    after = sw2.get_attribute("aria-checked")
    assert before != after  # 切换生效且刷新保持


def test_planet_page_renders(user_page):
    """T4 知识星球页渲染（普通用户入口开放）——SPA 导航进入"""
    user_page.locator('a[href="/chat/planet"]').first.click()
    user_page.wait_for_selector("text=新星球", timeout=10000)  # 建星按钮（入口开放验证）


def test_empty_suggestions_show_ai_autonomy(user_page):
    """T5 空对话推荐问题含 AI 自主示例。点「新对话」强制空态——
    置顶主对话是持久会话，T6 历史轮次的消息会留在里面，回导航后不再空态。"""
    user_page.locator('a[href="/chat"]').first.click()
    user_page.locator('button[aria-label="新对话"]').first.click()
    user_page.wait_for_selector("text=把自动朗读关掉", timeout=10000)


@pytest.mark.slow
def test_regenerate_button_exists(user_page):
    """T6 重新生成按钮存在于 AI 气泡（慢：真实对话）"""
    ta = user_page.locator("textarea").first
    ta.click()
    ta.fill("你好")
    user_page.keyboard.press("Enter")
    user_page.wait_for_selector('button[aria-label="重新生成"]', timeout=120000)


def test_c8_bubble_actions_collapse(user_page):
    """T17 C8（T37-C8 气泡操作收敛，2026-12-04 用户指令「保留5个常用的，
    多余的折叠」）：桌面=常用 5 平铺（朗读/复制/点赞/点踩/重新生成）+
    「⋯」折叠子面板（分享等，点外侧关闭）；手机=长按 sheet 5 常用 +
    「更多操作」展开折叠组（分享/重新生成）。主对话 AI 气泡来自 T6 慢用例
    及历史会话（持久化库）。"""
    page = user_page
    page.locator('a[href="/chat"]').first.click()
    page.wait_for_selector("textarea", state="visible", timeout=15000)
    rows = page.locator('.msg-actions:has(button[aria-label="朗读"])')
    # 气泡来源=上一轮 E2E/历史会话（持久化库）；无残留时本用例无法验证
    # 操作行形态，skip 而非 fail（2026-12-09：全量套件先跑后当前会话为空，
    # 20s 等到超时红过一次——验证对象是形态收敛，不是历史数据存在性）
    try:
        rows.first.wait_for(state="attached", timeout=8000)  # 消息 syncPoll 异步加载，先等出现再断言
    except Exception:
        pytest.skip("主对话无历史 AI 气泡（依赖上一轮 E2E/持久化库残留），跳过气泡操作行断言")
    assert rows.count() >= 1, "主对话应有带操作行的 AI 气泡（T6 或历史会话）"
    last = rows.last
    # 手机端长按目标=最早一个已完成气泡的元素句柄——移动视口下 .msg-actions
    # 条件不渲染（!isMobile 守卫），切视口后无法再定位，先拿住句柄再切。
    mb = rows.first.evaluate_handle("row => row.closest('.chat-msg-bubble')")
    # 常用 5 平铺 + 折叠入口在；分享不在平铺
    for label in ("朗读", "复制", "点赞", "点踩", "重新生成"):
        assert last.locator(f'button[aria-label="{label}"]').count() == 1
    assert last.locator('button[aria-label="更多操作"]').count() == 1
    assert last.locator('button[aria-label="分享"]').count() == 0
    # 点 ⋯ 弹折叠子面板：分享出现；点外侧遮罩关闭
    last.locator('button[aria-label="更多操作"]').click()
    pop = page.locator(".bubble-more-pop")
    pop.wait_for(state="visible", timeout=5000)
    assert pop.locator('button:has-text("分享")').count() >= 1
    page.mouse.click(10, 10)
    pop.wait_for(state="detached", timeout=5000)
    # 手机端：长按弹底部 sheet——5 常用平铺 + 「更多操作」展开折叠组。
    # 长按目标=最早一个已完成 AI 气泡（历史会话残留，showActions 恒在），
    # 不依赖「当前无活跃流」：上一版长按最后一个气泡并等「停止生成」消失
    # （生成+节奏重放全收尾）——峰时真实 LLM 慢/长回复重放可超 120s 偶发
    # 红过（2026-12-09 全量第三跑暴露）。形态验证只需任意已完成气泡，
    # T6 遗留的活跃流（若有）留给 T16 自等。
    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(400)  # 等 isMobile 重渲染（桌面操作行卸载）
    mb.evaluate("""(el) => {
      const t = new Touch({ identifier: 0, target: el, clientX: 195, clientY: 400 });
      el.dispatchEvent(new TouchEvent('touchstart',
        { bubbles: true, touches: [t], changedTouches: [t], targetTouches: [t] }));
    }""")
    sheet = page.locator(".voice-sheet")
    sheet.wait_for(state="visible", timeout=5000)
    # 长按开菜单后 700ms 内松手补发的 click 会被吞（防「即开即关」）——
    # 等过抑制窗口再点菜单项，否则 onClose 首击被吞菜单不关
    page.wait_for_timeout(800)
    for label in ("朗读", "复制", "自由复制", "点赞", "点踩"):
        assert sheet.locator(f'button:has-text("{label}")').count() >= 1
    assert sheet.locator('button:has-text("更多操作")').count() == 1
    assert sheet.locator('button:has-text("分享")').count() == 0
    sheet.locator('button:has-text("更多操作")').click()
    assert sheet.locator('button:has-text("分享")').count() >= 1
    assert sheet.locator('button:has-text("重新生成")').count() >= 1
    sheet.locator('button:has-text("取消")').click()
    sheet.wait_for(state="detached", timeout=5000)
    page.set_viewport_size({"width": 1280, "height": 900})
    page.wait_for_timeout(300)
    # 视口收窄时应用自动收起侧栏、恢复桌面宽不复位（ChatPage resize 既有
    # 行为）——重新展开，否则后续用例点不到侧栏里的窗口切换按钮
    if page.locator('div[aria-label="展开侧栏"]').count() >= 1:
        page.locator('div[aria-label="展开侧栏"]').click()
        page.wait_for_timeout(300)


def test_t66_user_bubble_identity_row(user_page):
    """T65 二次修正回归锁（2026-12-12）：用户气泡身份行（头像+名字）在气泡
    上方、与 AI 身份行同构——用户原话「头像和名字在气泡上面」两次修正才落
    实。锁定口径：身份行 bottom <= 气泡 top（上置）、名字可见、气泡右对齐。
    用户气泡来自 T6 慢用例及历史会话（持久化库），无残留时 skip。"""
    page = user_page
    page.locator('a[href="/chat"]').first.click()
    page.wait_for_selector("textarea", state="visible", timeout=15000)
    rows = page.locator('.chat-msg-row:has(.chat-msg-bubble)')
    try:
        rows.first.wait_for(state="attached", timeout=8000)
    except Exception:
        pytest.skip("主对话无历史气泡（依赖上一轮 E2E/持久化库残留），跳过身份行断言")
    # 用户气泡：身份行文本含测试账号昵称（display_name=username）
    user_row = page.locator('.chat-msg-row', has_text="__test_api_user__")
    try:
        user_row.first.wait_for(state="attached", timeout=5000)
    except Exception:
        pytest.skip("主对话无用户气泡残留，跳过身份行断言")
    geo = user_row.first.evaluate("""(row) => {
      const col = row.firstElementChild;          // 列容器
      const idRow = col.firstElementChild;        // 身份行
      const bubble = row.querySelector('.chat-msg-bubble');
      if (!idRow || !bubble) return null;
      const i = idRow.getBoundingClientRect();
      const b = bubble.getBoundingClientRect();
      const r = row.getBoundingClientRect();
      return { idAbove: i.bottom <= b.top + 1, nameInRow: idRow.innerText.length > 2,
               bubbleRightGap: Math.round(r.right - b.right),
               bubbleMaxRatio: Math.round((b.width / r.width) * 100) };
    }""")
    assert geo is not None, "用户行应有身份行与气泡"
    assert geo["idAbove"], f"身份行应在气泡上方：{geo}"
    assert geo["nameInRow"], "身份行应含用户名"
    assert geo["bubbleRightGap"] <= 1, f"气泡应右对齐：{geo}"
    assert geo["bubbleMaxRatio"] <= 67, f"用户气泡不应超过三分之二：{geo}"


def test_workspace_entry_in_cc_window(user_page):
    """T7 工作台入口：顶栏切 CC 窗口 → 「打开工作台」按钮。
    「打开工作台」只在 CC 窗口空态出现——测试账号有历史 CC 会话时恢复非空
    会话即不显示，退化直达工作台路由验证面板渲染。"""
    user_page.locator('button[aria-label="切换到Claude Code 独立窗口"]').first.click()
    try:
        user_page.wait_for_selector("text=打开工作台", timeout=10000)
    except Exception:
        user_page.goto(f"{BASE}/chat/agent/workspace")
        user_page.wait_for_selector("text=工作目录", timeout=10000)


def test_agent_memory_page(user_page):
    """T10 智能体记忆页（T30 P1-9，2026-12-01）：直达锚定分组 + 三 tabs +
    新建/展开/编辑/删除全链 + 执行窗口身份卡记忆入口（P1-7 挂账补挂）。
    自建主题用完即删——删除后列表回空态。"""
    page = user_page
    page.goto(f"{BASE}/chat/memory?agent=claude")
    page.wait_for_selector("text=智能体记忆", timeout=10000)
    assert page.locator("button", has_text="统筹").count() == 1
    assert page.locator("button", has_text="自动化").count() == 1
    page.locator("button", has_text="新建主题").first.click()
    page.fill('input[placeholder*="主题名"]', "E2E记忆主题")
    page.fill('textarea[placeholder*="记忆的内容"]', "E2E 写入的内容，随后删除。")
    page.locator("button", has_text="保存").first.click()
    page.wait_for_selector("text=E2E记忆主题", timeout=10000)
    # 展开正文
    page.locator("text=E2E记忆主题").first.click()
    page.wait_for_selector("text=E2E 写入的内容，随后删除。", timeout=10000)
    # 编辑保存（编辑态 textarea 无 placeholder，用可见态定位）
    page.locator('button[aria-label*="编辑 E2E记忆主题"]').first.click()
    page.wait_for_selector("textarea:visible", timeout=10000)
    page.fill("textarea:visible", "E2E 写入的内容（已编辑）。")
    page.locator("button", has_text="保存").first.click()
    page.wait_for_selector("text=E2E 写入的内容（已编辑）", timeout=10000)
    # 删除（confirm 弹窗自动接受）
    page.on("dialog", lambda d: d.accept())
    page.locator('button[aria-label*="删除 E2E记忆主题"]').first.click()
    page.wait_for_selector("text=E2E记忆主题", state="detached", timeout=10000)
    # 执行窗口身份卡记忆入口
    page.goto(f"{BASE}/chat")
    page.wait_for_selector("textarea", timeout=15000)
    page.locator('button[aria-label="切换到Claude Code 独立窗口"]').first.click()
    link = page.locator('a[aria-label="工作记忆"]').first
    link.wait_for(state="visible", timeout=10000)
    assert link.get_attribute("href") == "/chat/memory?agent=claude"


def test_mobile_viewport_layout(user_page):
    """T8 手机视口（vivo Chrome 口径）：输入区可见、工具行按钮不被裁。
    先回主对话——T7 兜底路径可能停在直达工作台路由（无聊天输入框）。"""
    user_page.locator('a[href="/chat"]').first.click()
    user_page.wait_for_selector("textarea", timeout=10000)
    user_page.set_viewport_size({"width": 390, "height": 844})
    user_page.wait_for_selector("textarea")
    # 输入区与发送按钮在视口内
    box = user_page.locator("textarea").first.bounding_box()
    assert box is not None and box["y"] + box["height"] <= 844 + 10
    # 自动朗读喇叭存在（2026-11-28 拍板）
    assert user_page.locator('button[aria-label*="自动朗读"]').count() >= 1


def test_admin_acceptance_and_release_pages(admin_page):
    """T9 后台：验收规范页 + 版本发布页渲染（管理员）——SPA 导航进入。
    侧栏菜单用 .admin-sidebar 容器定位：页面同时有桌面侧栏+移动 chip 两套
    同文本按钮（移动版桌面视口隐藏），全局文本匹配首个命中隐藏元素必超时。"""
    # 用 href 定位顶栏链接：text=管理 会被公告条（内容含「管理」）抢先匹配（2026-12-01 教训）
    admin_page.locator('a[href="/chat/admin"]').first.click()
    side = admin_page.locator(".admin-sidebar")
    side.locator("button", has_text="验收规范").first.wait_for(state="visible", timeout=10000)
    side.locator("button", has_text="验收规范").first.click()
    admin_page.wait_for_selector("text=部署验收规范", timeout=10000)
    side.locator("button", has_text="版本发布").first.click()
    admin_page.wait_for_selector("text=发布历史", timeout=10000)
    # 放量按钮「验收通过 · 放量全体用户」始终随状态卡渲染；版本数据异步
    # 拉取，全量跑后端繁忙时迟到——wait_for 等待渲染而非即时 count（时序
    # 偶发加固，2026-12-12）
    admin_page.locator("text=放量").first.wait_for(state="visible", timeout=10000)


def test_hold_to_talk_overlay_lifecycle_and_cancel(user_page):
    """T11 #36 微信式输入模型（2026-12-12 按用户原始规格「点一下=键盘输入、
    长按=语音输入、侧滑可编辑」重做）：零 ASR 路径（Playwright 假麦克风
    录音数据为空）。① 空输入+触屏 → 「按住 说话」条常驻（无语音模式切换、
    无发送/麦克风按钮）；② 点一下 → 切键盘输入（textarea 出现），失焦 →
    按住条回来；③ 长按 ≥450ms → 录音浮层 → 上滑 >120px「松开取消」→
    松手浮层退场、按住条保留、无消息发出、「已取消」提示条可感知（失败
    可感知回归锁，纪律 #9）；④ 长按后快速松手（有效录音 <1s）→
    「说话时间太短」提示条、同样零发送。
    触屏注入：init script 覆写 navigator.maxTouchPoints=1（useTouchDevice
    兜底检测）+ reload。手势用 dispatch_event 合成 pointer 事件（React
    委托监听照常触发；setPointerCapture 失败被 try/catch 吞掉）。"""
    page = user_page
    from playwright.sync_api import TimeoutError as PWTimeout
    # 触屏 mock 走 cookie：init script 在共享 context 上长期生效（不可移除、
    # 非 configurable 无法二次 defineProperty），cookie 跨 reload 存活——
    # e2e_touch=1 触屏、其余桌面（window 全局变量会在 reload 时被清掉）。
    # user_page 是模块级共享 context：本用例中途失败会把触屏态留给后续桌面
    # 用例（等 textarea 全超时级联挂）——finally 清 cookie 兜底还原
    page.context.add_init_script(
        "Object.defineProperty(navigator, 'maxTouchPoints', { get: () => (document.cookie.indexOf('e2e_touch=1') >= 0 ? 1 : 0) })")
    page.context.add_cookies([{"name": "e2e_touch", "value": "1", "url": BASE}])
    try:
        page.reload()
        # ① 空输入+触屏 → 按住条常驻，输入框/语音输入按钮全部被替换
        bar = page.locator('button[aria-label="按住说话"]').first
        bar.wait_for(state="visible", timeout=15000)
        assert page.locator("textarea").count() == 0
        assert page.locator('button[aria-label="语音输入"]').count() == 0
        # ② 点一下 → 键盘输入（textarea 出现）；失焦 → 空输入回到按住条。
        # 应用未 settle 时点击可能被重渲吞掉——重试 3 次（全量跑偶发 flake）
        for _ in range(3):
            page.locator('button[aria-label="按住说话"]').first.click()
            try:
                page.wait_for_selector("textarea", state="visible", timeout=2000)
                break
            except PWTimeout:
                continue
        else:
            raise AssertionError("点按住条 3 次后 textarea 仍未出现")
        page.locator("textarea").first.blur()
        bar.wait_for(state="visible", timeout=5000)
        # 历史消息加载稳定后取基线（reload 后立即计数=0、加载完=4 会误报「有新消息」）
        prev = -1
        for _ in range(8):
            cur = page.locator(".chat-msg-row").count()
            if cur == prev:
                break
            prev = cur
            page.wait_for_timeout(300)
        rows_before = page.locator(".chat-msg-row").count()
        # ③ 长按 → 录音浮层（发送档）→ 上滑 80px 转文字档（60-120px 微信两档
        # 全覆盖）→ 继续上滑 >120px 取消档 → 松手取消
        bar.dispatch_event("pointerdown", {"pointerId": 7, "pointerType": "touch",
                                           "clientY": 500, "bubbles": True})
        page.wait_for_selector("text=松开发送 · 上滑转文字 · 滑到顶取消", timeout=10000)
        bar.dispatch_event("pointermove", {"pointerId": 7, "pointerType": "touch",
                                           "clientY": 420, "bubbles": True})
        page.wait_for_selector("text=松开转文字（进输入框编辑）", timeout=5000)
        bar.dispatch_event("pointermove", {"pointerId": 7, "pointerType": "touch",
                                           "clientY": 300, "bubbles": True})
        page.wait_for_selector("text=松开取消", timeout=5000)
        bar.dispatch_event("pointerup", {"pointerId": 7, "pointerType": "touch",
                                         "clientY": 300, "bubbles": True})
        page.wait_for_selector("text=松开取消", state="detached", timeout=5000)
        # 终态可感知：提示条出「已取消」（此前 idle 终态文案全部不可见）
        page.wait_for_selector('[role="status"]', timeout=5000)
        assert "已取消" in page.locator('[role="status"]').first.inner_text()
        assert page.locator('button[aria-label="按住说话"]').count() >= 1
        assert page.locator(".chat-msg-row").count() == rows_before
        # ④ 长按后快速松手：有效录音 <1s → 「说话时间太短」，零发送。
        # 浮层出现后再等 600ms：getUserMedia/recorder.start 就绪（recStart 起算），
        # 而松手距浮层出现 <1s，录音时长必然 <1s
        bar.dispatch_event("pointerdown", {"pointerId": 7, "pointerType": "touch",
                                           "clientY": 500, "bubbles": True})
        page.wait_for_selector("text=松开发送 · 上滑转文字 · 滑到顶取消", timeout=10000)
        page.wait_for_timeout(600)
        bar.dispatch_event("pointerup", {"pointerId": 7, "pointerType": "touch",
                                         "clientY": 500, "bubbles": True})
        page.wait_for_selector("text=松开发送 · 上滑转文字 · 滑到顶取消",
                               state="detached", timeout=5000)
        page.wait_for_selector('[role="status"]:has-text("说话时间太短")', timeout=10000)
        assert page.locator(".chat-msg-row").count() == rows_before
    finally:
        # 兜底还原桌面形态（成败都走这里）：只清 cookie 不够——当前 document
        # 已按触屏挂载（bar 常驻无 textarea），必须 reload 让后续用例拿到 textarea。
        # 成功路径同样需要（用例结束仍停在触屏态）。还原失败不掩盖原失败
        try:
            page.context.clear_cookies()
            page.reload()
            page.wait_for_selector("textarea", state="visible", timeout=15000)
        except Exception:
            pass


@pytest.mark.slow
def test_direct_command_reply_not_blank(user_page):
    """T12 直接命令回答不空白（T33-C4）：发「1+1 等于几」→ 回答完成后最后
    一条 AI 气泡有内容。Agent 在线走桥接直接命令链（orchestrator 补 token +
    done.display_content 兜底双保险），离线时后端直连 LLM——两条路径都不
    允许用户看到空白回答（修复前：直接命令无 token 且前端丢弃
    display_content → 空泡）。不依赖「停止」按钮时序（直接命令快，按钮可能
    来不及被轮询到）：等行数 +2 且末行气泡非空。"""
    page = user_page
    page.set_viewport_size({"width": 1280, "height": 900})
    rows_before = page.locator(".chat-msg-row").count()
    page.locator("textarea").first.click()
    page.locator("textarea").first.fill("1+1 等于几")
    page.keyboard.press("Enter")
    page.wait_for_function(
        """() => {
          const rows = document.querySelectorAll('.chat-msg-row')
          if (rows.length < %d + 2) return false
          const b = rows[rows.length - 1].querySelector('.chat-msg-bubble')
          return !!b && b.innerText.trim().length > 0
        }""" % rows_before, timeout=120000)
    last_bubble = page.locator(".chat-msg-row").last.locator(".chat-msg-bubble").first
    content = last_bubble.inner_text().strip()
    assert content and content.strip() != "1+1 等于几"  # 有内容且不是用户气泡（允许引用问题）


# ═══════════════════════════════════════════════════════════════════════════
# T36-C5（2026-12-04）CC 桥接交互面：todo 卡 / 问题卡回传 / 斜杠命令浮层。
# 「mock bridge 流」：假桥接 Agent 用真实 AgentWSClient（生产 hello/pong/
# 事件序列化 + 后端 SSE + 前端渲染全走真路径），只把对话处理换成脚本化
# 回复——零 DeepSeek API 消耗，谷时段跑批不烧钱。
# ═══════════════════════════════════════════════════════════════════════════

BACKEND = os.getenv("E2E_API", "http://localhost:8000")
E2E_DEVICE_CODE = "E2EBRG36C5"  # 固定安装码：设备行幂等复用（跑多次不堆积）


class _FakeBridgeAgent:
    """脚本化 CC 桥接：真 WS 协议 + 假大脑。received 队列供测试断言
    「用户回复确实经 claude-stream 续聊到达本机」这一传输层事实。"""

    def __init__(self, device_id: int, secret: str):
        from agent.ws_client import AgentWSClient

        self.received = queue.Queue()  # 每请求一条 {"text": 末条用户消息, "rid": ...}
        # ws_client 的 server_url 是 ws:// 形态（真机 identity 同口径，
        # ws_client 内部拼 /api/v1/agent/ws/agent/{id}）
        ws_url = BACKEND.replace("http://", "ws://").replace("https://", "wss://")
        self.client = AgentWSClient(
            server_url=ws_url, agent_id=str(device_id),
            agent_name="E2E-CC假桥接", capabilities=["claude_code"],
            agent_token=secret, on_chat_request=self._handle)
        self._loop = None
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        import asyncio
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self.client.connect())

    def start(self):
        self._thread.start()
        for _ in range(100):  # 最多 10s：hello 已发、云端可见
            if self.client.status == "online":
                return
            time.sleep(0.1)
        raise RuntimeError("假桥接 Agent 未能上线（检查本地后端 8000 与设备行）")

    def stop(self):
        import asyncio

        self.client._running = False

        def _close():
            async def _c():
                try:
                    await self.client._ws.close()
                except Exception:
                    pass
            asyncio.create_task(_c())

        if self.client._ws is not None and self._loop is not None:
            self._loop.call_soon_threadsafe(_close)
        self._thread.join(timeout=5)

    async def _handle(self, req):
        """脚本化回复（真协议事件序列）。斜杠命令走真展开代码（不含 LLM）。"""
        from agent.bridge_interaction import expand_slash_command
        from agent.cc_workspace import resolve_project_dir
        from yuanai_core.core.schemas import (
            done, error_event, question_event, sender_event, todo_event, token,
        )

        rid = req.request_id
        last = ""
        if req.messages:
            m = req.messages[-1]
            if isinstance(m, dict):
                c = m.get("content", "")
                if isinstance(c, list):
                    c = "".join(p.get("text", "") for p in c
                                if isinstance(p, dict) and p.get("type") == "text")
                last = (c or "").strip()
        self.received.put({"text": last, "rid": rid})
        yield sender_event("claude", rid)
        if last.startswith("E2E-TODO"):
            yield token("收到任务，我先登记清单。", rid)
            yield todo_event([
                {"content": "扫描数据文件", "status": "completed"},
                {"content": "清洗与去重", "status": "in_progress", "activeForm": "正在清洗与去重"},
                {"content": "生成分析报告", "status": "pending"},
            ], rid, sender="claude")
            yield token("清单已登记，开始执行。", rid)
            yield done("", "", rid)
        elif last.startswith("E2E-ASK"):
            yield token("动手前有个信息要确认。", rid)
            yield question_event("请问要用蓝色还是绿色的主题？", rid, sender="claude")
            yield done("", "", rid)
        elif last.startswith("E2E-PACE"):
            # 回显唯一标记（会话历史持久化在库里，固定文案会被上一轮残留污染断言）
            yield token(f"节奏层测试内容{last.split('E2E-PACE')[-1].strip()}", rid)
            # 拿全前窗口：token 已到前端缓冲但不得上屏（T37-C4 拿全后重放）
            await asyncio.sleep(2.0)
            yield done("", "", rid)
        elif last.startswith("/"):
            expanded, err = expand_slash_command(last, resolve_project_dir())
            if expanded is not None:
                yield token(expanded, rid)
                yield done(expanded, "", rid)
            else:
                yield error_event(err or "未知命令", rid)
        else:
            yield token(f"已收到回答：{last}", rid)
            yield done("", "", rid)


@pytest.fixture(scope="module")
def fake_cc_bridge():
    """为 E2E 管理员创建绑定设备 + 拉起假桥接 Agent WS。
    claude-stream 白名单口径：admin 角色天然放行（测试账号不进白名单 env，
    不加白名单配置零环境改动）。"""
    from db.session import AgentDevice, get_db

    db = get_db()
    admin = db.get_user_by_username(ADMIN_USER)
    assert admin is not None, f"E2E 管理员 {ADMIN_USER} 不存在（前置：本地后端+库就绪）"
    uid = int(getattr(admin, "id", 0))
    secret = secrets.token_hex(32)
    with db.session() as sess:
        dev = sess.query(AgentDevice).filter_by(install_code=E2E_DEVICE_CODE).first()
        if dev is None:
            dev = AgentDevice(install_code=E2E_DEVICE_CODE)
            sess.add(dev)
        dev.agent_secret = secret
        dev.user_id = uid
        dev.enabled = 1
        sess.commit()
        device_id = dev.id
    agent = _FakeBridgeAgent(device_id, secret)
    agent.start()
    yield agent
    agent.stop()


def _switch_to_cc_window(page):
    # 前置用例可能把共享页面带到后台/工作台等路由——CC 按钮只在主对话，
    # 先经顶栏回主对话（SPA 导航，不整页刷新防限流）
    cc_btn = page.locator('button[aria-label="切换到Claude Code 独立窗口"]').first
    try:
        cc_btn.wait_for(state="visible", timeout=2500)
    except Exception:
        page.locator('a[href="/chat"]').first.click()
        page.wait_for_selector("textarea", state="visible", timeout=15000)
        cc_btn.wait_for(state="visible", timeout=15000)
    cc_btn.click()
    page.wait_for_selector("textarea", state="visible", timeout=15000)
    return page.locator("textarea").first


def _drain_text(agent, pred, timeout=10):
    """按内容匹配 drain 共享队列：三个测试共用一个 module 级 received 队列，
    按序 pop 会拿到别的测试的条目（串扰）——跳过不匹配项直到命中目标。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            item = agent.received.get(timeout=max(0.1, deadline - time.monotonic()))
        except queue.Empty:
            break
        if pred(item["text"]):
            return item
    raise AssertionError("队列中没有匹配的请求文本")


def test_cc_window_todo_card(fake_cc_bridge, admin_page):
    """T13 任务清单卡（T36-C1/C2/C3 全链）：CC 窗口发任务 → 假桥接回
    sender+token+todo 事件 → 前端渲染任务清单卡（3 项、计数 1/3、
    正在执行任务名显示）。"""
    page = admin_page
    ta = _switch_to_cc_window(page)
    ta.click()
    ta.fill("E2E-TODO 帮我处理昨天的销售数据")
    page.keyboard.press("Enter")
    page.wait_for_selector("text=任务清单", timeout=30000)
    assert _drain_text(fake_cc_bridge, lambda t: t.startswith("E2E-TODO"))["text"].startswith("E2E-TODO")
    items = page.locator(".todo-item")
    assert items.count() == 3
    texts = [items.nth(i).inner_text() for i in range(3)]
    assert texts[0].startswith("扫描数据文件")
    assert texts[1].startswith("清洗与去重")
    assert texts[2].startswith("生成分析报告")
    # 2026-12-12 审查修复：text=任务清单 .first 会命中历史消息里的同文文本
    # ——改锚 .todo-card（最新卡 .last，头行=卡片第一个子 div）
    header = page.locator(".todo-card").last.locator("div").first.inner_text()
    assert "1/3" in header and "正在清洗与去重" in header  # 计数 + 进行中任务


def test_cc_window_question_card_reply_continues(fake_cc_bridge, admin_page):
    """T14 问题卡 + 回复续聊（T36-C2 【提问】约定链）：CC 发任务 → 假桥接
    回 question 事件 → 前端问题卡；用户回复 → 经 claude-stream 续聊再次
    到达本机（假桥 received 队列实证传输层）→ 假桥确认收到。"""
    page = admin_page
    ta = _switch_to_cc_window(page)
    ta.click()
    ta.fill("E2E-ASK 帮我做一份周报")
    page.keyboard.press("Enter")
    page.wait_for_selector("text=请问要用蓝色还是绿色的主题？", timeout=30000)
    assert page.locator("text=在输入框回复即可继续任务").count() >= 1
    assert _drain_text(fake_cc_bridge, lambda t: t.startswith("E2E-ASK"))["text"].startswith("E2E-ASK")
    ta.click()
    ta.fill("蓝色")
    page.keyboard.press("Enter")
    page.wait_for_selector("text=已收到回答", timeout=30000)
    got = _drain_text(fake_cc_bridge, lambda t: t == "蓝色")
    assert got["text"] == "蓝色"


def test_cc_window_slash_menu_and_expand(fake_cc_bridge, admin_page):
    """T15 斜杠命令浮层 + 展开（T36-C2/C3）：CC 窗口输入 / 弹出命令浮层
    （内置 /help /clear，本机命令清单空=假桥未注册回调）；点选 /help 填入
    输入框；发送 → 假桥接用真 expand_slash_command 代码回命令清单文案。"""
    page = admin_page
    ta = _switch_to_cc_window(page)
    ta.click()
    ta.fill("/")
    menu_help = page.locator('button:has-text("/help")').first
    menu_help.wait_for(state="visible", timeout=10000)
    assert page.locator('button:has-text("/clear")').count() >= 1
    menu_help.click()
    assert ta.input_value().strip() == "/help"
    page.keyboard.press("Enter")
    page.wait_for_selector("text=可用斜杠命令", timeout=30000)
    page.wait_for_selector("text=/clear —— 开启新会话", timeout=15000)
    assert _drain_text(fake_cc_bridge, lambda t: t.startswith("/help"))["text"].startswith("/help")


@pytest.mark.slow
def test_pace_replay_shows_content_after_done(fake_cc_bridge, admin_page):
    """T16 节奏层 v2 拿全后重放（T37-C4）：done 前 token 只进缓冲不上屏，
    done 后按阅读速度揭示——token 已到前端、done 未到期间页面不得出现该文本。"""
    page = admin_page
    ta = _switch_to_cc_window(page)
    # 等上一用例的流完全收尾（replay 揭示完、停止按钮消失）再发——生成中
    # Enter 会进排队（T16 批次 2），排队 drain 的时序不可控会污染断言窗口
    page.wait_for_selector('button[aria-label="停止生成"]', state="detached", timeout=120000)
    # 唯一标记：会话历史持久化在库里，固定文案会被上一轮的残留污染断言
    marker = f"P{int(time.time()) % 1000000:06d}"
    resp = f"节奏层测试内容{marker}"
    ta.click()
    ta.fill(f"E2E-PACE {marker}")
    page.keyboard.press("Enter")
    # 请求到达假桥接（token 已发出，done 2s 后才发）：缓冲期文本不得上屏
    assert _drain_text(fake_cc_bridge, lambda t: t.startswith("E2E-PACE"))["text"].startswith("E2E-PACE")
    time.sleep(0.8)
    assert resp not in page.inner_text("body")
    # done 后按阅读速度重放揭示（9 字 ≈1.2s 内上屏）
    page.wait_for_selector(f"text={resp}", timeout=15000)


def test_user_bubble_align_setting(user_page):
    """T17 用户气泡位置设置（T47 二次反馈 2026-12-07 用户实测「靠左靠右没用」）：
    设置页「气泡布局」卡切靠右/靠左 → 对话页用户气泡在消息列右缘/左缘。
    回归背景：v1 实现把对齐写在内层列 alignItems，外层列 alignItems 收缩内列
    到内容宽后内层对齐成空操作——两个设置渲染完全一样。此用例直接断气泡
    中心 x 与视口中心比较（1280 视口消息列居中，左右两态分居 640 两侧，
    气泡宽远小于列宽故阈值稳健）。定位用唯一问句「2+3 等于几」——直接命令
    式提问 AI 只答数字不回引用问句，行内 has_text 唯一命中且用户行在 AI 行
    之前取 .first。默认态即靠右（getStoredBubbleAlign 兜底 'right'），故先
    切「靠右」再切「靠左」再切回，三态自包含、不依赖用例顺序。"""
    page = user_page
    page.set_viewport_size({"width": 1280, "height": 900})
    page.locator('a[href="/chat"]').first.click()
    page.wait_for_selector("textarea", state="visible", timeout=10000)
    page.locator("textarea").first.click()
    page.locator("textarea").first.fill("2+3 等于几")
    page.keyboard.press("Enter")
    # 2026-12-12 审查修复偶发红：Enter 后立刻点进设置页会与消息 POST 竞速
    # ——先等用户行上屏（POST 已落库）再导航，回对话页历史重载必然含该行
    page.wait_for_function(
        """() => Array.from(document.querySelectorAll('.chat-msg-row'))
           .some(r => (r.textContent || '').includes('2+3 等于几'))""",
        timeout=30000)

    def user_bubble():
        # 用户行在 AI 行之前，取 .first 防 AI 回复引用问句造成误中
        return (page.locator(".chat-msg-row",
                             has=page.locator(".chat-msg-bubble", has_text="2+3 等于几"))
                .first.locator(".chat-msg-bubble").first)

    def bubble_center():
        box = user_bubble().bounding_box()
        assert box, "用户气泡不可见（消息列布局异常？）"
        return box["x"] + box["width"] / 2

    def set_align(v):
        page.locator('a[href="/chat/settings"]').first.click()
        page.wait_for_selector(f'button[aria-label="用户气泡靠{v}"]', timeout=10000)
        page.locator(f'button[aria-label="用户气泡靠{v}"]').click()
        page.locator('a[href="/chat"]').first.click()
        # 会话历史持久化：回对话页等用户行渲染出来再量坐标
        page.wait_for_function(
            """() => Array.from(document.querySelectorAll('.chat-msg-row'))
               .some(r => (r.textContent || '').includes('2+3 等于几'))""",
            timeout=30000)

    set_align("右")
    assert bubble_center() > 640, "默认/靠右时用户气泡应在视口右半侧"
    set_align("左")
    assert bubble_center() < 640, "切「靠左」后用户气泡应在视口左半侧"
    set_align("右")
    assert bubble_center() > 640, "切回「靠右」后用户气泡应回到视口右半侧"


def _account_switch_flow(browser, viewport):
    """T18 核心流程（桌面/移动双视口共用）：添加账号 → 激活新账号 → 免密切回 →
    两账号俱在 + savedAccounts 落两行。移动视口额外断言：顶栏触发按钮（只留
    头像）在视口内、下拉菜单右锚定不超出视口右缘；昵称断言移动端不可用
    （顶栏无昵称文本、头像首字可能相同），改用 currentUser 存储快照断言。"""
    ctx, pg = _login_page(browser, TEST_USER, TEST_PASS, viewport=viewport)
    try:
        _input_ready = _input_ready_selector(viewport)
        trigger = pg.locator('button[aria-label="账号"]')
        name_before = trigger.text_content().strip()
        if viewport:
            tbox = trigger.bounding_box()
            assert tbox and tbox["x"] >= 0 and tbox["y"] >= 0, "移动端顶栏账号按钮不在视口内"

        # 顶栏切换器 → 添加账号（add 模式：已登录不重定向，留在登录页填新账号）
        trigger.click()
        if viewport:
            mbox = pg.locator('div[role="menu"]').bounding_box()
            assert mbox and mbox["x"] >= 0 and mbox["x"] + mbox["width"] <= viewport["width"] + 5, \
                f"移动端账号菜单超出视口右缘：{mbox}"
        pg.locator('button[aria-label="添加账号"]').click()
        pg.wait_for_selector('input[placeholder="用户名"]', state="visible", timeout=10000)
        # add 模式提示 + 已存账号选择器（登录页=切换第二入口）俱在
        assert pg.locator('text=登录后将切换为新账号').count() >= 1, "add 模式提示缺失"
        assert pg.locator(f'button[aria-label="切换账号 {TEST_USER}"]').count() >= 1, "登录页已存账号选择器缺失"

        # 登录 ADMIN_USER：激活新账号，原账号保留在本机列表
        pg.fill('input[placeholder="用户名"]', ADMIN_USER)
        pg.fill('input[placeholder="密码"]', TEST_PASS)
        pg.locator(".login-btn").click()
        pg.wait_for_selector(_input_ready, state="visible", timeout=20000)
        if viewport:
            cur = pg.evaluate("JSON.parse(localStorage.getItem('currentUser') || 'null')")
            assert cur and cur.get("username") == ADMIN_USER, "登录后 currentUser 快照应为 ADMIN_USER"
        else:
            name_admin = pg.locator('button[aria-label="账号"]').text_content().strip()
            assert name_admin and name_admin != name_before, "登录新账号后顶栏昵称应变化"

        # 切回 TEST_USER：免密切换（整页刷新，token/currentUser 快照替换）
        pg.locator('button[aria-label="账号"]').click()
        pg.locator(f'button[aria-label="切换账号 {TEST_USER}"]').click()
        pg.wait_for_selector(_input_ready, state="visible", timeout=20000)
        cur = pg.evaluate("JSON.parse(localStorage.getItem('currentUser') || 'null')")
        assert cur and cur.get("username") == TEST_USER, "免密切回后 currentUser 快照应为 TEST_USER"
        if not viewport:
            name_back = pg.locator('button[aria-label="账号"]').text_content().strip()
            assert name_back == name_before, "免密切换回原账号后顶栏昵称应复原"

        # 切换器列表两账号俱在（TEST_USER=当前账号行，ADMIN=可切换行）+ 本机存储落两行
        pg.locator('button[aria-label="账号"]').click()
        assert pg.locator('button[aria-label="账号信息"]').count() >= 1, "当前账号行缺失"
        assert pg.locator(f'button[aria-label="切换账号 {ADMIN_USER}"]').count() >= 1, "另一账号行缺失"
        accs = pg.evaluate("JSON.parse(localStorage.getItem('savedAccounts') || '[]')")
        names = [a["username"] for a in accs]
        assert sorted(names) == sorted([TEST_USER, ADMIN_USER]), f"savedAccounts 应含两账号，实际 {names}"
    finally:
        ctx.close()


def test_account_switch(browser):
    """T18 账号切换（T48 2026-12-08 用户立项「加个可切换账号的功能」）：
    桌面 1280 + 手机 390 触屏双视口各跑一遍核心流程（T40 双端功能一致——
    同一套切换器组件按端形态适配）。核心流程：TEST_USER 登录 → 顶栏切换器
    「添加账号」→ ADMIN_USER 密码登录（激活新账号、旧账号保留）→ 切回
    TEST_USER（免密——首次登录后信任本机）→ 断言顶栏昵称随切换变化（桌面；
    移动端顶栏只留头像无昵称文本，改断 currentUser 存储快照）、切换器列表
    两账号俱在、savedAccounts 落两行；移动端额外断言触发按钮在视口内 +
    菜单右锚定不出屏。
    独立 context（不依赖 module 共享 fixture）——切换=整页刷新式状态替换，
    会破坏共享 page 的登录态，必须自己登录；后端 RATE_LIMIT_DISABLED=1
    豁免限流（模块注释⑧口径），四次登录不撞 429。无真实 LLM 调用。"""
    _account_switch_flow(browser, None)                             # 桌面 1280
    _account_switch_flow(browser, {"width": 390, "height": 844})    # 手机 390 触屏


def test_t51_note_editor_codemirror(user_page):
    """T19 笔记编辑器 CM6 换芯（T51 2026-12-08 用户拍板「写笔记的体验会很初级」）：
    装饰渲染（标题/粗体/斜体/列表标记即时生效）→ [[ 自动弹补全 → 预览切换
    （DiagramMdContent 管道保留）→ 保存。数据准备走 API（建星球+自由笔记），
    UI 只断编辑器行为；收尾删星球（无真实 LLM 调用，不标 slow）。"""
    import requests

    page = user_page
    token = page.evaluate(
        "() => sessionStorage.getItem('token') || localStorage.getItem('token')")
    assert token, "登录态 token 缺失"
    api = "http://localhost:8000/api/v1"
    h = {"Authorization": f"Bearer {token}"}

    # 幂等准备：清同名残留（上次失败泄漏的星球会让 text= 定位命中两个）
    for p in requests.get(f"{api}/planet/list", headers=h, timeout=10).json().get("planets", []):
        if p.get("name") == "T51E2E编辑器":
            requests.delete(f"{api}/planet/{p['id']}", headers=h, timeout=10)
    r = requests.post(f"{api}/planet", json={"name": "T51E2E编辑器", "description": ""},
                      headers=h, timeout=10)
    assert r.status_code == 200, r.text
    pid = r.json()["planet"]["id"]
    try:
        # 导入最小 OPML 建导图（星球零导图时无树、笔记不可达）→ 轮询 job。
        # 导图标题取文件名——文件名即断言的唯一锚点。
        opml = ('<?xml version="1.0" encoding="UTF-8"?>'
                '<opml version="2.0"><head><title>T51E2E导图</title></head><body>'
                '<outline text="根节点"><outline text="子节点1"/></outline></body></opml>').encode('utf-8')
        r = requests.post(f"{api}/planet/{pid}/import",
                          files=[("files", ("T51E2E导图.opml", opml, "text/x-opml"))],
                          headers=h, timeout=10)
        assert r.status_code == 200, r.text
        job_id = r.json()["job_id"]
        for _ in range(40):
            j = requests.get(f"{api}/planet/jobs/{job_id}", headers=h, timeout=10).json()
            if j.get("status") == "done":
                break
            time.sleep(0.5)
        assert j.get("status") == "done", f"导入 job 未完成：{j}"
        maps = requests.get(f"{api}/planet/{pid}/maps", headers=h, timeout=10).json()["maps"]
        assert maps, "导入后应有导图"
        mid = maps[0]["id"]
        r = requests.post(f"{api}/planet/notes",
                          json={"planet_id": pid, "map_id": mid, "title": "T51E2E笔记",
                                "content": "# 一级标题\n\n**粗体字**和*斜体字*\n\n- 列表项"},
                          headers=h, timeout=10)
        assert r.status_code == 200, r.text

        # 进入星球 → 点导图 → 树中点笔记 → 编辑
        page.locator('a[href="/chat/planet"]').first.click()
        page.wait_for_selector("text=T51E2E编辑器", timeout=10000)
        page.locator("text=T51E2E编辑器").first.click()
        page.wait_for_selector("text=T51E2E导图", timeout=10000)
        page.locator("text=T51E2E导图").first.click()
        page.wait_for_selector("text=T51E2E笔记", timeout=10000)
        page.locator("text=T51E2E笔记").first.click()
        page.wait_for_selector('button:has-text("编辑")', timeout=10000)
        page.locator('button:has-text("编辑")').first.click()

        # CM6 实例 + 装饰渲染（标题/粗体/斜体/列表标记）
        page.wait_for_selector(".cm-editor", timeout=10000)
        assert page.locator(".cm-md-heading").count() >= 1, "标题装饰未渲染"
        assert page.locator(".cm-md-bold").count() >= 1, "粗体装饰未渲染"
        assert page.locator(".cm-md-italic").count() >= 1, "斜体装饰未渲染"
        assert page.locator(".cm-md-list-mark").count() >= 1, "列表标记装饰未渲染"

        # [[ 自动弹补全（两字符照常输入，第二下 [ 弹列表）
        cm = page.locator(".cm-content").first
        cm.click()
        page.keyboard.type("[[")
        page.wait_for_selector(".cm-tooltip-autocomplete", timeout=5000)
        page.keyboard.press("Escape")

        # 预览切换：编辑实例卸载、渲染管道接管（DiagramMdContent 口径不变）
        page.locator('button:has-text("预览")').first.click()
        page.wait_for_selector(".cm-editor", state="detached", timeout=5000)
        assert page.locator("text=一级标题").count() >= 1, "预览未渲染标题"
        page.locator('button:has-text("编辑")').first.click()

        # 保存走原链路（onSave → API PUT → 「已保存」）
        page.locator('button:has-text("保存")').first.click()
        page.wait_for_selector("text=已保存", timeout=5000)
    finally:
        requests.delete(f"{api}/planet/{pid}", headers=h, timeout=10)


if __name__ == "__main__":
    print("跑法：npm run build && npm run preview（前端）+ 后端 8000，再 pytest test/e2e -m e2e -v")
