# 当前会话交接单

> 维护纪律（2026-11-22 立规）：**每次 commit 时更新下面三行**——新会话启动/压缩时钩子会自动把本文件注入上下文，无缝接续。压缩前的完整对话另有全量存档（data/session-archive/，gitignore）。

## 当前任务

用户部署中（推拉建）；**E2E 自动化已跑通（9/9 全绿 ×2 连跑，~25s）**——三大根因已修：登录按钮字距空格、共享会话+限流豁免、隐藏元素选择器。用户部署结果待反馈。

## 最近改动

- **E2E UI 自动化跑通**（test/e2e/test_e2e_ui.py 9 用例：登录/顶栏/设置持久化/
  知识星球/空态推荐/重新生成/工作台入口/手机视口/后台验收与版本发布页）：
  共享登录会话+SPA 内导航（9 用例各自登录撞 60次/分限流必 429）；后端需
  RATE_LIMIT_DISABLED=1 启动（官方 pytest 豁免开关）；E2E_HEADLESS=0 可看
  有头演示；顺手修产品 bug——listSessions 429 时把错误对象当数组返回导致
  整页 ErrorBoundary（frontend/src/api/index.ts）
- T28 灰度发布全套（stable/next 双目录/cookie 分流/版本发布页/微信式红点/
  自动初始化）+ 部署前检查三修（nginx 语法雷/清华源 403 双源兜底/check 脚本
  对齐）+ 经验沉淀（docs/lessons.md +9 条、predeploy_check +nginx 校验）
- 立规入记忆：①「能在代码解决的不要交给我，只做推拉建」② 验收清单成文档
  给管理员（docs/acceptance-checklist.md，后台「验收规范」页）③ 手机用
  Chrome 弃微信（vivo 适配）
- 待部署批次 22+ commit（迁移 0041 + 验收 18 项清单）

## 下一步

- 等部署结果：出问题先查前端是否新版（登录页版本号）、nginx 分流是否生效
  （管理员 cookie 看 next）
- 部署后走灰度流程：管理员验收 → 后台「版本发布」放量
- 本地后端现带 RATE_LIMIT_DISABLED=1 运行（E2E 需要）——重启时保持
- 保留挂账：②剩余信封化、T9 CC 浏览器 MCP、T11 星球远期、UI 配色选项 A
