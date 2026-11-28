# 当前会话交接单

> 维护纪律（2026-11-22 立规）：**每次 commit 时更新下面三行**——新会话启动/压缩时钩子会自动把本文件注入上下文，无缝接续。压缩前的完整对话另有全量存档（data/session-archive/，gitignore）。

## 当前任务

**生产白屏已定位并修复（02240d9），等用户推拉建重部署**——部署后跑生产冒烟
（SMOKE_BASE=https://cjyuanai.cn）全绿才走验收放量。用户部署结果待反馈。

## 最近改动

- **生产白屏事故修复**（T28 跨容器文件操作 bug）：stable 初始化原放后端容器
  而目录在前端容器（无共享卷）→ 静默落空 → /assets 全 404 白屏。修复=文件
  操作收口前端容器：入口脚本（sync next/init stable/ops 通道）+ html_data
  共享卷 + release.py 改 ops 指令轮询 + predeploy_check +[5/5] 结构校验
- **生产冒烟测试**（test/e2e/test_prod_smoke.py 7 项纯 HTTP）：部署后先跑
  再放量——已实测对故障现场报 4 项 FAIL（assets/version.json/静态文件）
- **E2E UI 自动化跑通**（test/e2e/test_e2e_ui.py 9 用例）：
  共享登录会话+SPA 内导航（各自登录必撞 60次/分限流）；后端需
  RATE_LIMIT_DISABLED=1 启动；E2E_HEADLESS=0 可看有头演示；顺手修产品
  bug——listSessions 429 时把错误对象当数组返回致整页 ErrorBoundary
- **Agent v20261128 已打包并上传发布**（双产物 sha256 对账一致，令牌文件
  已清空保留）
- T28 灰度发布全套（stable/next 双目录/cookie 分流/版本发布页/微信式红点/
  自动初始化）+ 部署前检查三修（nginx 语法雷/清华源 403 双源兜底/check 脚本
  对齐）+ 经验沉淀（docs/lessons.md +9 条、predeploy_check +nginx 校验）
- 立规入记忆：①「能在代码解决的不要交给我，只做推拉建」② 验收清单成文档
  给管理员（docs/acceptance-checklist.md，后台「验收规范」页）③ 手机用
  Chrome 弃微信（vivo 适配）
- 待部署批次 22+ commit（迁移 0041 + 验收 18 项清单）

## 下一步

- **用户推拉建重部署（含 02240d9 修复）**→ 说一声我立刻跑生产冒烟验证：
  SMOKE_BASE=https://cjyuanai.cn pytest test/e2e/test_prod_smoke.py -v
  （全绿 = 白屏修复生效：assets 逐一 200 + version.json 合法）
- 冒烟全绿后走灰度流程：管理员验收 → 后台「版本发布」放量（放量/回滚
  已修好，经 ops 通道由前端容器执行）
- 本地后端现带 RATE_LIMIT_DISABLED=1 运行（E2E 需要）——重启时保持
- 保留挂账：②剩余信封化、T9 CC 浏览器 MCP、T11 星球远期、UI 配色选项 A
