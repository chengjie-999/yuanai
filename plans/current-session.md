# 当前会话交接单

> 维护纪律（2026-11-22 立规）：**每次 commit 时更新下面三行**——新会话启动/压缩时钩子会自动把本文件注入上下文，无缝接续。压缩前的完整对话另有全量存档（data/session-archive/，gitignore）。

## 当前任务

**生产修复批次全部落地（2026-11-28 晚）**：白屏/放量判定/www 域名/exe 证书
四修全部部署+冒烟 7/7 绿；等用户重启 exe Agent 验证工作模式聊天，然后走
管理员验收 18 项 → 放量。

## 最近改动

- **分享页气泡对齐聊天气泡渲染**（2026-11-29 批次 commit4）：正文 GFM
  markdown（markdown-it-py 表格/删除线/任务清单/自动链接，HTML 全量转义，
  自定义 fence 语言标签头代码块）+ 消息分享标题改说话人短标题（「用户的
  消息」/「{sender} 的回复」不截正文——用户反馈初版摘录与气泡内容重复且
  过长）；会话分享气泡同口径；test_message_share.py 24 用例全绿
- **消息分享入口全端统一**（2026-11-29 批次 commit3）：api/index.ts
  shareMessage + ChatPage handleShareMessage（copyText 统一复制）+ ChatView
  透传 onShareMessage；MessageBubble 桌面操作行/块头/长按菜单分享入口；
  Landing/About 页脚品牌回链；docs/features.md 增补
- **手机块菜单统一 + PNG 高清 + 图片下载**（2026-11-29 批次 commit2）：
  长按菜单删「放大」恢复「查看/复制源码」（4590d21 只搬了下载的回归）+
  三块菜单同构复用同一数组；svgToPngBlob 按 viewBox 分辨率矢量重栅格化
  （2x-4x 封顶 2048）修 PNG 模糊；纯图片消息补操作行/长按菜单（保存图片）
- **单条消息分享后端**（2026-11-29 手机长按菜单升级批次）：share.py 抽公共
  页面壳 + 品牌两处回链 `<a href="/">` + POST/DELETE /chat/share/message/
  {session_id}/{msg_id}（确定性 ID m+sha256[:32]，幂等免索引）+ 渲染 ```svg
  围栏/图片 base64 内嵌（img 上下文不执行脚本）+ 22 用例全绿
- **生产白屏事故修复**（T28 跨容器文件操作 bug）：文件操作收口前端容器
  （入口脚本 sync/init/ops 通道 + html_data 共享卷 + release.py ops 轮询）
  + predeploy_check [5/5] 结构校验
- **生产冒烟测试**（test_prod_smoke.py 7 项纯 HTTP，部署后先跑再放量）
- **www 域名修复**：xy_fe cookie 带主域 + www 301 回主域（管理员从 www
  永远看不到 next 新版的根因；nginx 新增 www 301 server 块）
- **exe 工作模式聊天修复**：spec 打包 certifi 证书（依赖刷新后 langchain
  走 httpx，缺 cacert.pem → [Errno 2]；娱乐模式纯云端故未暴露）——已重建
  v20261128 上传覆盖发布，用户 exe 重启自动更新
- **E2E UI 自动化跑通**（9 用例）+ listSessions 429 崩溃兜底
- **Agent 下载卡三改**：历史版本折叠 + 指南简化 + 版本列表置顶（用户拍板）
- **T29 小程序生态立项登记**（方案+看板+任务清单九项，挂账待开工）
- T28 灰度发布全套（stable/next 双目录/cookie 分流/版本发布页/微信式红点/
  自动初始化）+ 部署前检查三修（nginx 语法雷/清华源 403 双源兜底/check 脚本
  对齐）+ 经验沉淀（docs/lessons.md +9 条、predeploy_check +nginx 校验）
- 立规入记忆：①「能在代码解决的不要交给我，只做推拉建」② 验收清单成文档
  给管理员（docs/acceptance-checklist.md，后台「验收规范」页）③ 手机用
  Chrome 弃微信（vivo 适配）
- 待部署批次 22+ commit（迁移 0041 + 验收 18 项清单）

## 下一步

- **手机长按菜单升级批次（4 commit：a211d84/5c7a46a/8375378 + 分享页
  渲染对齐修复）已落地待部署**：后端 1118 全量 + 24 分享用例全绿、前端
  build 绿（末次修复纯后端）；无迁移无 Agent 改动。用户本地手机 Chrome
  按 docs/acceptance-checklist.md J1-J12 自测 → 没问题再推拉建 → 部署后
  重新分享任一会话验证品牌回链 + 生产冒烟
- **用户重启 exe Agent（关两个开一个）→ 验证工作模式聊天恢复**
- 管理员验收：cjyuanai.cn（www 已 301）管理员登录自动带 xy_fe=next cookie
  看 next 版，对照后台「验收规范」页 18 项清单逐项过 → 后台「版本发布」
  点「验收通过 · 放量全体用户」
- 需要回退随时点「退回旧版」；每次部署后先跑生产冒烟再放量
- **T29 小程序生态已立项登记**（四决策已拍板，九项任务挂账），建议放量后开工
- 本地后端现带 RATE_LIMIT_DISABLED=1 运行（E2E 需要）——重启时保持
- 保留挂账：②剩余信封化、T9 CC 浏览器 MCP、T11 星球远期、UI 配色选项 A
