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

## 2026-11-22 ~ 11-28 批次教训（审计三批/UI 统一/朗读/灰度发布）

10. **ruff --fix 会删「函数内 root_path 导入」——那是测试 monkeypatch 注入点**（2026-11-22）：模块级 from-import 的旧绑定绕过 monkeypatch（函数内 import 每次动态取模块属性），ruff 判 F401 误删后测试行为静默改变（审计日志写进真实目录）。定稿：此类函数内导入加 `# noqa: F401` + 注释「测试注入点」；notebook 演示资产按 cell 判定会误删跨 cell import，已 extend-exclude。
11. **shell `&` 后台启动的进程随命令会话退出被杀**（2026-11-23 前端「起来了又挂」两连发）：本地服务一律用 run_in_background 常驻任务启动；Windows 下路径分隔符在脚本扫描/豁免表里统一 replace('\','/') 再比较。
12. **本地联调设备绑定错用户 = 「Agent 在线但云端说离线」**（2026-11-26 实锤）：本机 agent_identity.json 的设备在生产注册，本地库绑定在别的用户——get_agent 找不到绑定即回退云端。联调检查项：设备 id 在本地库存在且绑定当前测试账号。
13. **TTS 流格式标注必须首字节嗅探**（2026-11-26 朗读跳读根因）：后端 DeepSeek TTS 请求 wav 可能返回 mp3（ID3）或 wav——统一标 audio/mpeg 让老内核（微信 X5）解码失败 → 该段 onerror 被跳过 =「跳读/突然结束」。定稿：sniffAudioMime（RIFF=wav / 0xFF/ID3=mp3），帧与裸流都按实际格式；聚合 blob 继承首片段类型。
14. **所有异步等待循环必须有超时兜底**（2026-11-26 朗读「点喇叭不读」根因）：等待循环悬挂 → speaking 恒 true → 之后点击全被判「打断」。60s 强制收尾 + 状态复位。
15. **手机浏览器 autoplay：合成完再 play() 已离开手势上下文**（2026-11-28 手机朗读无声）：点按手势内立即播放静音 AudioContext 解锁，后续 play 放行。
16. **配置文件追加内容必须验证块结构**（2026-11-28 部署雷）：nginx 的 named location 被追加到 http 块外——语法错误部署必挂。predeploy_check 增 nginx 花括号平衡 + named location 层级校验。
17. **镜像源故障 ≠ 依赖漂移**（2026-11-28）：清华 pypi 403 导致 statsmodels「找不到」——先在备用源验证包真实存在，再决定是修 requirements 还是加源兜底。Dockerfile 双源（清华主+阿里云 extra）已成定式。
18. **API 路由前缀重复注册 = 404 迷惑**（2026-11-28）：子路由自带全路径前缀又被聚合路由补前缀，路径变成 /api/v1/admin/api/v1/...——聚合到 admin 的子路由只写相对前缀。
19. **模块级 `os.getenv` 常量在 import 时冻结——测试里改 env 是空操作**（2026-11-30）：rag.MILVUS_HOST 在 import 时读 env 成模块常量；全量测试更早的文件已导入 rag 后，test_rag_isolation 顶部的 os.environ 赋值失效，客户端连上残留旧库（released 态）查询全 101。定稿：测试夹具直接改写模块常量 + 重置模块级缓存（如 `_db = None`）；另配残留旧库场景回归验证修复有效性。
20. **FastAPI 固定段路由被路径参数路由遮蔽（注册序）**（2026-12-01）：/calls/stats 定义在 /calls/{session_id} 之后——FastAPI 按注册序匹配，请求 /calls/stats 被 {session_id} 当 session_id="stats" 吞掉，返回 200 {"calls":[]} 而非 404，迷惑性极强（带 token 实测才实锤）。定稿：固定段路由必须写在同前缀参数路由**之前**（段数不同不遮蔽，如 /calls/by-agent/{agent} 不受影响）。
21. **嵌套 /chat/* 下的内层 Routes 用相对路径**（2026-12-01）：AppLayout 挂在 `<Route path="/chat/*">` 下，其内部 `<Routes>` 的 path 按相对解析——写 `path="/chat/memory"` 实际匹配 /chat/chat/memory，直达路由 404（App.tsx 顶栏 href 却是完整路径，两端不一致）。定稿：内层 Route 只写相对段（`/memory`），resolvePanel/深链 href 仍用完整路径 /chat/...；新路由加 E2E 直达用例兜底。
22. **新增 LLM 工具必须同时登记三处**（2026-12-01）：_registry 的 TOOL_MODULES（exe 打包静态追踪）+ tool_gate 分级（漏登记默认 L3 fail-closed=云端直连被拦截）——守门员测试 test_gate_declared_tools_cover_all_shared 会在全量测试兜住，登记完跑一遍 gate 测试再提交。
23. **E2E text= 选择器会被动态内容抢先匹配**（2026-12-01）：text=管理 匹配到公告条文本（公告含「管理」二字）而非顶栏链接，点击落空不报错、后续等待全超时——比 selector 写错更难查。定稿：入口/导航一律用稳定属性定位（`a[href="..."]`/aria-label），text= 只用于等待渲染断言。
24. **测试不留数据残留：候选窗口 limit 会被历史垃圾撑爆**（2026-12-01）：claim_ready_plan_steps 候选按 plan_id 排序 limit 40——计划测试每次留 1 个 running 计划（step2/3 依赖不满足永远 pending），22 次残留后新计划的 step1 排在候选窗口之外，claim 返回空、断言 0==1。定稿：写库的测试必须自带清理（try/finally 删自己建的行），发现「越跑越绿变红」先查残留数据。**（2026-12-04 再犯同科）断言与清理用非唯一键 + 清理范围过宽**：test_agent_usage_upload_endpoint 用真实模型名 "deepseek-flash" 过滤/断言、finally 删全部 source=="agent" 行——live 审批验证时真 Agent 上传的真实用量行撞进断言（len 9≠3）且被误删（真实数据丢失），复跑又全绿造成「自我愈合」假象。定稿：断言与清理一律用本测试专属随机 marker（uuid 后缀），清理只删 marker 行——真实流量数据永不被测试触碰。
25. **PUT 走 authHeaders 缺 Content-Type → FastAPI 422**（2026-12-01）：authHeaders 只带 Authorization，JSON body 的 PUT 必须用 headers()（含 Content-Type）——422 不是业务校验失败，先查请求头。
26. **同块 SSE 事件批次内 messagesRef 与 setMessages 失同步 = 卡片/工具被静默抹掉**（2026-12-04 T36 E2E 假桥接必现）：todo/question 分支只 `setMessages(updater)` 不写 messagesRef——事件全在同一 chunk 同步到达时 React 未及渲染，done 收尾/下一 token reveal 从陈旧 ref 重建数组 → 刚挂的 todos/questions 被覆盖消失（真 LLM 事件间隔秒级不触发，假桥接/快速工具流必现，极其难查）。定稿：流式事件分支「从 messagesRef.current 算新数组 → 同步写 messagesRef.current + 直值 setMessages」——ref 是流内同任务读写的唯一事实源；排查「事件明明到了浏览器但 UI 不渲染」先抓 SSE 原文（init script 包装 fetch）再二分前后端。
27. **跨层适配器的类型契约必须有端到端验证——集成层从无测试的 bool/字符串错配只有 live 验证暴露**（2026-12-04 T36 live 审批验证真 bug）：审批决议链路上 `stream()` 决议分支 `set_result(bool(approve))`，而 SDK loop 的 `_wait_decision` 只认字符串 `in ("approve","deny")`——`True not in (...)` → None → 全部误判「超时 deny」：同意也变拒绝、审计标签错记超时（单测全绿：test_claude_loop 的 mock 直接返回字符串，桥接适配层 `_wait_decision_future` 透传 bool 的错配没有任何测试覆盖）。修复：源头映射 `return "approve" if result else "deny"` + 回归测试锁两端（决议分支写入 bool、等待方收到字符串）。定稿：适配层（本协议→SDK 契约）加代码时同步写跨层契约测试；「单测全绿但 live 不通」先画决议值在各层的类型流转图，逐层核对。
28. **E2E 等「流结束」的信号要选全程存在的 DOM 证据——wait_for_selector(state='detached') 在无匹配时立即通过是陷阱**（2026-12-04 T37-C8 流式态长按必现）：`.stream-cursor` 只在有内容后渲染——「正在回复…」空泡阶段（首字未到）游标不存在，`wait_for_selector('.stream-cursor', state='detached')` 此时**立即通过**（Playwright detached 语义=等匹配数归零，已是零就直接过），测试以为流结束了实际还在等首字；对空泡长按也不弹菜单（showActions=false → 无菜单项 → 处理器不挂载，符合设计）。定稿：等待信号选**流全程存在的元素**——输入区「停止」按钮 loading 期间从流开始到结束恒在（`count()>0` 才 wait detached，已流完直接跳过）；加插桩（原生 capture 监听 + 500ms 计时器追踪 + 元素打标查 remount）一次性定位「事件到了哪一层、计时器设没设、DOM 换没换」，比反复猜快得多。
