# 验收清单 · 2026-12-09 CC 工作流 + 项目工作台批次（T56）

> 迁移 0044。
> 部署要点：后端+前端（git pull + 构建）；数据库自动执行迁移 0044（projects 表 + chat_session.project_id 列，inspect 幂等）；**Agent exe 必须重打**（本批含 agent 侧改动：cc_workspace ensure_project、claude_bridge 按项目 cwd、claude_loop _work_root、WS create/switch_project 处理器）——打包后重新安装覆盖旧版。唯一不可省略的用户动作：本机补 DeepSeek API key（官方集成指南 https://api-docs.deepseek.com/zh-cn/quick_start/agent_integrations/claude_code）。

### K. 项目工作台 + 一步安装

| # | 验收项 | 入口 | 步骤 | 成功标志 |
|---|--------|------|------|---------|
| K1 | 项目列表与切换 | 网站 CC 窗口顶栏 | 点「项目」chip → 下拉 → 新建「官网改版」 | 列表出现「官网改版」；选中后 chip 显示该项目名；cwd 条变为 `%LOCALAPPDATA%\XiaoYuanAI\projects\官网改版` |
| K2 | 文件夹实际创建 | 本机 | 打开 `%LOCALAPPDATA%\XiaoYuanAI\projects\官网改版` | 文件夹存在，含 CLAUDE.md（项目模板）、.claude/settings.json、scripts/hooks、.git |
| K3 | CC 按项目工作 | CC 窗口 | 选中「官网改版」后发「用一句话说出你当前所在目录」 | 回答指向官网改版项目文件夹（不在源码仓库） |
| K4 | 会话按项目过滤 | CC 窗口 | 在「全部项目」看会话列表 → 切到「官网改版」 | 列表只剩该项目下（或无归属）的会话；新建会话自动归属该项目 |
| K5 | 同名幂等 | 项目下拉 | 再新建一次「官网改版」 | 不报错、列表只有一个「官网改版」（幂等返回已有） |
| K6 | 非法名拦截 | 项目下拉 | 新建「a/b」「con」 | 提示不能创建（人话报错） |
| K7 | 归档 | 项目下拉/设置 | 归档「官网改版」 | 列表默认不再显示；归档项目切换被拒「已归档」 |
| K8 | 说明书呈现 | 网站对话（CC 窗口或主对话） | 问「怎么安装本地终端？Claude Code 环境怎么配置」 | 回答完整呈现一步安装说明书（下载→托盘打开终端→一键补全→DeepSeek key 官方链接），不是凭印象编的步骤 |
| K9 | 一步安装 | 全新电脑（或卸装后） | 网页下载安装包 → 双击安装 → 托盘右键「打开终端」 | 有 CC 环境直开 CC 终端；环境不完整自动跳「Claude Code 环境」卡点「一键补全」；无 key 自动落 yuan 终端（零配置可用） |
| K10 | 离线容错 | 本机关掉小元AI Agent | 网站新建项目 | 建行成功，提示「本机 Agent 离线，首次使用项目时自动创建文件夹」；重开 Agent 后选中该项目 → 文件夹自动补齐 |

### L. 常规回归

| # | 验收项 | 步骤 |
|---|--------|------|
| L1 | 基础链路 | 登录 → 发消息 → 收到回复 → 停止生成生效 |
| L2 | CC 窗口回归 | 无项目选中时（全部项目）CC 对话照常工作（回落全局目录） |
| L3 | 手机端 | CC 窗口项目 chip 可用；消息同步正常 |
