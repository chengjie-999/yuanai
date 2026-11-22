# 开发经验教训（T24 从 CLAUDE.md 拆分，2026-11-22）

> 全量代码审查沉淀；新增教训先写这里再在 CLAUDE.md 纪律区挂一行指针。

## 开发经验教训（2026-09-04 全量代码审查沉淀）

1. **跨文件复制私有 helper 必漏 import**：照抄 `_get_db/_verify_session_owner` 用法却不带定义 → 运行时 NameError，py_compile 查不出。复制后立即 grep 验证每个名字在本模块可解析，或提共享模块。
2. **mount-only useEffect 冻结 props 闭包**：长生命周期 RTC 回调必须走 `propsRef.current = props` 每帧刷新模式（VoiceCall 已示范），否则 loading 守卫失效、会话反复新建。
3. **同一数据实体只允许一条写入路径**：新增写路径前先问幂等键在哪。
4. **工具输出全链路必须有截断上限**（2026-11-03 消息消失事故）：fetch_url 抓 5MB 网页全文 → 云端直连 tool_end 无截断落 META → 击穿 ai_chat.content TEXT(64KB) → /chat/save 500 → 刷新后消息消失。凡新工具先问「最坏输出多大」，回传/落库/塞回模型三处都要截断（chat.py `_cap_tool_output` 20K + crawl.py 50K 双保险，迁移 0026 列扩 MEDIUMTEXT 兜底）。
5. **大文件下载要浏览器原生进度：`<a href>` 直链 + `?token=` 白名单，不要 fetch+blob**（2026-11-06 两轮踩坑）：`<a href>` 导航不带 Authorization header 会 401；fetch+blob 方案虽能带 header 但整包进内存、无进度反馈（按钮「下载中」期间浏览器毫无动静，200MB exe 体验灾难）。定稿：下载类端点（agent/download-exe）进 middleware `_extract_token` query 白名单（与 chat/image 同款先例），前端 `<a href="...?code=..&token=JWT">` 直链——浏览器下载管理器接管（原生进度条/断点续传/零内存），token 入 URL 是已接受的先例折衷（nginx 日志可见 JWT，勿推广到敏感数据端点）。
6. **exe 冻结模式下 `__file__` 指向 _MEI 临时解包目录——一切 `__file__` 旁写文件都是启动崩雷**（2026-11-06 tray 启动即崩 FileNotFoundError）：`config/settings.py` 把 `.jwt_secret` 写 `__file__` 旁，exe 下 config/ 非真实文件夹 + 临时目录退出即清。凡秘密/配置/数据写入一律走 `utils/data_path` 的 `frozen_data_root()`（%LOCALAPPDATA%\XiaoYuanAI\，.env/身份/配置同地）；新增代码先问「exe 模式下这条路径存在吗、退出后还在吗」。回归测试 test_frozen_settings.py 子进程模拟 sys.frozen。
7. **PowerShell 对话框结果回传必须无 BOM**（2026-11-11 真机踩坑）：`[System.Text.Encoding]::UTF8` 自带 BOM（EF BB BF）——WriteAllText 写回的路径带 BOM，Python 按 utf-8 读入后 BOM 变路径首字符 → 路径不再以盘符开头 → abspath 错拼 cwd → 「设置失败：目录不存在: …bin\<BOM>C:\Users\…」。定稿：PowerShell 侧 `[System.Text.UTF8Encoding]::new($false)` 无 BOM 写回 + Python 读取侧 `lstrip('﻿')` 双保险（pick_directory 与 _inputbox_ps 同修，回归测试 4 项锁死）。凡 PowerShell/外部进程写临时文件回传 Python 的通道都要问「带不带 BOM」。
8. **PyInstaller 单文件 _MEI 残留清理不能只跳过自己**（2026-11-12 真机事故）：`_cleanup_mei_residue` 只跳过当前进程解包目录——托盘在跑（目录 `_MEI182002`）时点「终端对话」，子进程启动清理把父进程**正在使用**的解包目录当残留删（加载中的 DLL 锁住删不掉、`_tcl_data` 等未锁文件被删光）→ 残缺目录被下次启动复用 → `FileNotFoundError: Tcl data directory ..._tcl_data not found` 启动即崩。定稿：目录名 `_MEI{pid}` 解析 PID 后 `OpenProcess` 探测存活——存活进程在用一律跳过（宁留不删），test_tray_updater 补回归。凡清理共享/临时目录的代码都要问「另一个进程正在用这个目录时会发生什么」。
9. **同一条消息不要走两条通道进模型**（2026-11-18 分享会话实测「最新问题发两遍」）：前端 history 发完整数组（末条=本轮 prompt）+ 后端再追加 prompt 为末条 user——模型把最新问题看两遍（实测模型自报「本条出现 2 次，重复」）。凡「history + prompt」双字段协议：发送侧剥掉与 prompt 同文的末条，接收侧兜底再剥（`_drop_trailing_prompt_dup`，/stream 与 /claude-stream 双链路共用），prompt 信封的 turn 计数也随之归位（此前因重复多算 1）。
