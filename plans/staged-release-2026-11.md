# 灰度发布方案（2026-11-28 用户立项：「先部署新版本，管理员先更新，管理员点击验收通过再给用户更新」）

**状态**：✅ 已落地（2026-11-28，八步全完成 + 测试 4 项）。
**目标**：新版本部署后仅管理员可见（先行验收），管理员后台点「验收通过」才放量全体用户；退回旧版天然可回滚。与 `docs/acceptance-checklist.md` 验收规范闭环。

## 架构

```
服务器前端目录
  /usr/share/nginx/html/stable/   ← 全体用户当前版本（验收过）
  /usr/share/nginx/html/next/     ← 新构建待验收版本
nginx 分流：
  有 cookie xy_fe=next → root next/
  否则 → root stable/
后端：
  管理员登录响应 Set-Cookie xy_fe=next（HttpOnly 免设；仅 UI 分流无敏感）
  后台「版本发布」页 → POST /api/v1/admin/release（promote/rollback）
    promote = 服务器文件复制 next → stable（Python 本地代码，符合服务器命令最少化）
    rollback = stable 保持旧版天然回滚（next 重命名/保留）
  发布历史落 models.json `_release`（版本/时间/操作人）
```

## 执行计划（按序）

1. **后端 release 模块** `api/v1/admin/release.py`：
   - `GET /admin/release`：状态（stable/next 版本号文件读取、发布历史、当前是否待验收）
   - `POST /admin/release/promote`：next→stable 复制（shutil.copytree 先备份 stable.bak）→ 写历史 → 返回新状态
   - `POST /admin/release/rollback`：stable.bak 恢复 → 历史记录
   - 版本号来源：前端构建时注入 `next/version.json` / `stable/version.json`
   - 注册 main.py（admin 前缀 require_admin）
2. **登录分流标记** `api/v1/auth/router.py login`：
   - role==admin → Set-Cookie `xy_fe=next; Path=/; Max-Age=86400`（响应头；非 HttpOnly——nginx 读 cookie）
   - email-login 分支同处理
3. **nginx 分流规则** `deploy/nginx.conf`（+部署说明写 docs）：
   - `map $cookie_xy_fe $fe_root { default stable; "next" next; }`
   - root /usr/share/nginx/html/$fe_root
   - SPA fallback try_files 同现规则
4. **前端构建目录约定**：
   - `deploy/Dockerfile.frontend` 构建输出改 next 目录（首次部署 stable 为空 → 部署文档说明首次部署需手动把 next 复制为 stable 一次）
   - `scripts/predeploy_check.py` 增加 next/version.json 注入检查
5. **后台「版本发布」页** `frontend/src/components/admin/ReleaseTab.tsx`：
   - 状态卡：当前用户版本（stable X）/待验收版本（next Y）/发布历史列表
   - 按钮：「验收通过（放量全体用户）」（confirm 弹窗）/「退回旧版」
   - 导航放「概览」组（与验收规范并列）
6. **版本可见性**：登录页 footer + 设置页显示前端版本号（读取 /version.json 静态文件，构建注入）
7. **测试** `test/test_release.py`：
   - 登录 admin 响应含 xy_fe cookie、普通用户不含
   - promote：next→stable 复制 + 历史落盘 + 幂等（重复 promote 拒绝或覆盖确认）
   - rollback：bak 恢复
   - 未鉴权 401（require_admin）
8. **文档**：docs/acceptance-checklist.md 加「灰度发布流程」节；CLAUDE.md 指针/看板状态同步

## 时序

```
部署（git pull + build → next/ 更新）
  → 管理员登录（cookie=next）→ 看到新版 → 按验收清单逐项验
  → 验收通过 → 后台点「放量」→ stable ← next → 全体用户新版
  → 有问题 → 「退回旧版」→ stable.bak 恢复 → 用户无感
```

## 风险与对策

- 首次部署 stable 为空 → 部署文档明确首次部署执行一次 `cp -r next stable`（或 nginx map 默认 next 当 stable 缺失）——nginx `try_files` 兜底
- cookie 分流仅 UI 层 → 用户清 cookie 即回 stable（安全）；cookie 不涉及鉴权
- 文件复制原子性 → copytree 到临时目录 + os.replace 目录切换

## 验收（本功能自身）

- 本地模拟：登录 admin 得 cookie；普通用户无 cookie 路由 stable；promote/rollback 文件操作与历史正确
- 部署后真机：管理员看新版、用户看旧版；放量后全员新版；回滚用户无感
