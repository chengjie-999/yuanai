# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包规格：小元AI 本地 Agent（桌面托盘程序）"""

import sys
from pathlib import Path

import certifi
from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH).resolve().parent  # agent/ → 项目根

a = Analysis(
    [str(ROOT / 'agent' / 'tray.py')],
    pathex=[str(ROOT)],
    binaries=[],
    datas=[
        # SSL 根证书（2026-11-28 修复「工作模式聊天 [Errno 2] No such file or
        # directory」）：依赖刷新后 langchain 走 httpx 客户端，create_ssl_context
        # 默认分支读 certifi.where()——exe 里没打包 cacert.pem 必炸 FileNotFoundError。
        # 打包后 certifi.where() 落到 _MEIPASS/certifi/cacert.pem
        (certifi.where(), 'certifi'),
        # 注意：不打包 .env（内含 API Key，分发会泄露；运行时从数据根 %LOCALAPPDATA%\\XiaoYuanAI\\.env 读取）
        (str(ROOT / 'skills'), 'skills'),
        (str(ROOT / 'agent' / 'datanalysis' / 'scripts'), 'agent/datanalysis/scripts'),
        (str(ROOT / 'agent' / 'datanalysis' / 'crawl'), 'agent/datanalysis/crawl'),
        (str(ROOT / 'agent' / 'datanalysis' / 'tools'), 'agent/datanalysis/tools'),
        # 报告模板（export.py 用 FileSystemLoader 按 __file__ 定位，frozen 下需随包分发）
        (str(ROOT / 'yuanai_core' / 'pure' / 'report_template.html'), 'yuanai_core/pure'),
        # 智能体能力边界身份卡（agent_docs 加载器 frozen 下从 _MEIPASS 读）
        (str(ROOT / 'docs' / 'agents'), 'docs/agents'),
        # CC 委派安全钩子模板（2026-11-08）：内建 workspace 惰性初始化时复制落地
        # （exe 下 CC_PROJECT_DIR 未设时 guard_ready 曾永远 fail-closed）
        (str(ROOT / 'scripts' / 'hooks' / 'claude_guard.py'), 'scripts/hooks'),
        # 终端 TUI v4 Textual 渲染层（2026-11-15）：CSS 资源文件随包分发
        # （打包批次验证：启动失败仍回退 v3 ptk 路径，非致命）
        *collect_data_files('textual'),
        # Playwright node driver（T42 C3 2026-12-05）：无官方 pyinstaller hook，
        # driver（node.exe + package）必须随包分发——frozen 下 _driver.py 按
        # __file__ 相对定位 _MEIPASS/playwright/driver/node.exe。
        # 浏览器二进制零捆绑（channel="chrome" 走系统 Chrome），driver 是
        # playwright 本身的运行器，无法省。
        *collect_data_files('playwright'),
    ],
    hiddenimports=[
        'yuanai_core', 'yuanai_core.core', 'yuanai_core.core.lc', 'yuanai_core.core.chat', 'yuanai_core.core.schemas',
        'yuanai_core.core.message', 'yuanai_core.core.views',
        'yuanai_core.memory', 'yuanai_core.memory_store',
        'yuanai_core.pure', 'yuanai_core.pure.calculate', 'yuanai_core.pure.crawl', 'yuanai_core.pure.files', 'yuanai_core.pure.stats', 'yuanai_core.pure.analysis', 'yuanai_core.pure.cookie',
        'yuanai_core.pure.plan', 'yuanai_core.pure.export', 'yuanai_core.pure.ssrf',
        'yuanai_core.pure.model_upgrades', 'yuanai_core.pure.dsml',
        'yuanai_core.pure.mindmap_parser', 'yuanai_core.pure.web_search', 'yuanai_core.pure.vault_note',
        'yuanai_core.pure.intent_router',
        # 工具模块：由 _registry 静态字面量导入自动打包（新增工具改 _registry 即可，
        # 无需再逐个登记本清单）
        'yuanai_core.tools', 'yuanai_core.tools._registry',
        'yuanai_core.usage', 'yuanai_core.planet_convert', 'yuanai_core.rag_base',
        'yuanai_core.utils', 'yuanai_core.utils.image',
        'skills',
        'agent', 'agent.main', 'agent.ws_client', 'agent.orchestrator', 'agent.intent_classifier',
        'agent.claude_bridge', 'agent.claude_loop', 'agent.bootstrap', 'agent.bridge_policy',
        'agent.vault_sync',
        # CC 环境自部署（T35 P0）：panel.py 顶层 import，纯 stdlib 零新依赖
        'agent.panel', 'agent.cc_env',
        'agent.plan_executor', 'agent.pet_events',
        # 发布版内置终端（2026-11-11）：托盘「终端对话」exe 自建控制台跑
        # agent.terminal REPL——rich/prompt_toolkit 惰性导入也随 bytecode 分析
        'agent.terminal', 'rich', 'prompt_toolkit',
        # 终端 TUI v4（2026-11-15）：Textual 渲染层——terminal 内 try 懒加载，
        # 失败回退 v3 ptk；显式登记防 bytecode 分析漏收子模块
        'agent.textual_ui', 'agent.mcp_server', 'textual', 'textual.drivers', 'textual.widgets',
        'textual.containers', 'textual.screen', 'textual.css', 'textual.binding',
        'textual.message', 'textual.reactive', 'mcp', 'mcp.server.mcpserver', 'mcp.types',
        'agent.scripts', 'agent.scripts.registry', 'agent.scripts.tools',
        'agent.agents', 'agent.agents.base', 'agent.agents.automation',
        'agent.tools', 'agent.tools._registry', 'agent.tools.errors',
        'agent.tools.browser_tools', 'agent.tools.browser_tools.core', 'agent.tools.browser_tools.perception',
        'agent.audit', 'agent.audit.core', 'agent.audit.parser',
        'agent.rag',
        'spiderlx', 'spiderlx.core.browser', 'spiderlx.core.browser_manager',
        'spiderlx.anti.cdp', 'spiderlx.anti.ua', 'spiderlx.anti.cookie.core', 'spiderlx.anti.cookie.playwright',
        # Playwright（T42 C3 2026-12-05）：selenium 15 行 hiddenimports 退役。
        # sync_api 动态生成模块 + greenlet C 扩展显式登记防 bytecode 漏收；
        # node driver 数据文件见 datas 段 collect_data_files('playwright')
        'playwright', 'playwright.sync_api', 'playwright.sync_api._generated',
        'playwright._impl', 'playwright._impl._driver', 'playwright._impl._connection',
        'greenlet',
        'config', 'config.settings',
        'utils', 'utils.sensitive_data', 'utils.data_path',
        'db', 'db.session', 'db.cache', 'db.redis_client',
        'pystray', 'PIL', 'PIL.Image', 'PIL.ImageDraw',
        'tkinter',
        'websockets', 'langchain_openai', 'langgraph', 'langgraph.prebuilt',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['torch', 'torchvision', 'torchaudio',
              # C1 合规（2026-10-29）：pyautogui 的传递依赖 pymsgbox/mouseinfo
              # 为 GPL-3.0+——冻结进对外分发的 exe 会构成 GPL 组合作品，
              # 与闭源商业定位冲突（审计报告极高危 #1）。业务未用其对话框功能，
              # 排除后 pyautogui 其余功能不受影响
              'pymsgbox', 'mouseinfo'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=None,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=None)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='yuanai-agent',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # 纯托盘后台程序：无黑窗口，双击后只剩托盘图标
    disable_windowed_traceback=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / 'agent' / 'agent_icon.ico') if (ROOT / 'agent' / 'agent_icon.ico').exists() else None,
)
