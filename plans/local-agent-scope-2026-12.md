# T39 本地 Agent 能力对普通用户不开放（2026-12-04 用户立项）

**状态：✅ 已落地（2026-12-04 晚，1 commit 前后端同守）→ 🔄 已被 T55 反转（2026-12-09 用户拍板「下载+注册连接全开」，602f673 前后端同守整体撤销——`_user_has_local_access`/`_require_local_access`/三处载荷注入/4 处端点守卫/前端收敛全部移除，自服务取码与下载清单对登录用户全开放；详见 plans/admin-ops-2026-12.md T55）**

## 用户定调原文

「还有就是本地agent相关的就不提供给普通用户了」

## 背景与动机

1. **定位**：大方向「网站/移动端 = 主对话入口操控本地智能体」——操控的是**用户自己的**本地智能体；普通用户没有本地 Agent（无设备绑定、无凭证），本地相关功能对其无意义
2. **安全**：云边安全评估结论「账号被盗 = 操控本机」——普通用户入口越少暴露本地概念，攻击面越小（呼应 T38）
3. **现状**：本地能力大多已天然隔离（设备凭据绑定 admin 设备、云端依赖工具 _check_identity 前置检查），剩余问题是**普通用户界面仍可见本地 Agent 相关入口**

## 范围（已逐项核实）

| 项 | 核实结论 | 处理 |
|----|----------|------|
| 侧栏本地动态清单 | 普通用户可见 CC/自动化窗口入口 | ✅ 普通用户 `agents=[]`，只留统筹主对话 |
| Agent 下载/安装引导 | 用户面 AgentPage 下载卡 + 自服务取码 | ✅ 按 has_local_access 隐藏下载卡/取码入口 |
| 「Claude Code 环境」面板 | **无 web 入口**（本地托盘 Agent 面板，网站不渲染） | 不动 |
| 执行窗口/委派卡 | 委派仅设备绑定触发（天然隔离） | 核实无普通用户路径可达，不动 |
| T22 智能体面（llms.txt/agents/*.md） | 给 AI 爬虫看的公开文档 | 不动（不是用户界面） |
| 本机 MCP/终端形态 | 本地软件，普通用户装了也没用 | 不动 |

**不变**：管理员（用户本人）完整体验不变；T37 CC 窗口 cwd 等本地操控功能照常（面向设备绑定用户）；yuan 终端（无凭证本地终端）不受影响。

## 实施（1 commit 前后端同守）

**判定单点**：`api/v1/auth/router.py` `_user_has_local_access(user_id, username, role)`——admin / CC 桥接白名单用户名 / 存在 enabled 设备行（已绑定或管理员签发待装码）→ True；普通用户（无任何设备行）→ False。三处用户载荷注入 `has_local_access`（密码登录 / 邮箱登录 / /auth/check）。

**后端守卫（安全层，前端可绕过故端点自己守）**：
- `/agent/my-code` GET/POST、`/agent/download-exe` → 无权限 403「本地智能体功能未对当前账号开放」
- `/agent/downloads` → 无权限返回空清单（`{"default_version": "", "versions": []}`，旧前端缓存页平滑降级）
- 已有守卫不受影响：`/agent/status`、`/commands`、`/cwd`（`_require_bound_agent` 设备绑定）；`/agent/register`（安装码即凭证，公开）；exe 自动更新走静态 `{base}/downloads/version.json`（无鉴权静态路径，T28 已迁出）

**前端收敛（体验层，fail-open）**：`user?.has_local_access !== false`——旧缓存无此键放行，防 admin 在 /auth/check 刷新前闪失本地 UI，安全靠后端兜底：
- 侧栏本地清单、ChatPage 模式切换 guard（`handleSwitchKind` 单一漏斗覆盖侧栏/深链/任务卡/指示条）、chatMode 默认 'cloud'
- AgentPage 除用量卡外全部隐藏；UserPage「本机 Agent」行隐藏 + 新增「用量与充值」直达充值中心
- 顶栏 AgentStatus 链接、`/agent` 路由、App.tsx 同口径

**测试**：`test/test_t39_local_access.py` 5 用例（信号三态 + download-exe 403 + downloads 空清单，专属账号自清理）；`test_agent_my_code.py` 补普通用户 403；`test_agent_versions.py` 普通用户空清单断言移至 t39 文件（auth_headers fixture 用户历史残留设备行，lesson #24 口径）。

**验收**：普通用户账号全程不见本地 Agent 字样/入口；管理员账号零变化。

## 不做的事

- 不影响管理员/设备绑定用户任何现有能力
- 不动 T22 智能体公开文档面（给 AI 爬虫的，非用户界面）
- 不动本地软件形态（exe/yuan/CC 终端）
