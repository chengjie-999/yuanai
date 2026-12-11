# T63 验收工作流修复 + 验收文档分版本（2026-12-11 立项）

> 2026-12-11 用户四问：「这版本验收是怎样的？为啥部署了管理员也是老版的？
> 验收成功后验收文档应该显示已验收；现在不同版本的验收文档是写在一起的，
> 这样验收不方便吧。要验收，负责验收的管理员应该先体验到部署后的能力吧」
>
> **状态：✅ 已落地（2026-12-11 谷时开工当日完成，用户拍板「go 全按推荐」）**——
> C1 cookie 补全+续期 / C2 顶栏验收预览徽章 / C3 验收文档分版本 / C5 部署冒烟脚本全落地；
> C6 工作流文档已先行落地（d1c3a39/fe3c5cd）；C4 打包随本批交付收尾执行。
> 验证：test_release 6 绿 + test_agent_docs 10 绿 + 后端全量 pytest 1688 绿 3 skip +
> 前端 tsc/build 绿 + 冒烟脚本本地链路实测健康（生产 cjyuanai.cn 部署后正式跑）。

## 一、现状盘查（T28 灰度发布机制，2026-11-28 建）

验收机制原设计（deploy/frontend-nginx.conf + api/v1/admin/release.py + 后台两页）：

1. 部署（git pull + compose build）→ 新前端进服务器 `next/` 目录，`stable/`（全体用户版）不动
2. 管理员登录 → 响应带 `xy_fe=next` cookie → nginx map 按 cookie 把管理员分流到 next 目录——**管理员先体验新版，这正是「管理员先体验到部署后的能力」的设计意图**
3. 后台「版本发布」页挂红点提示有待验收版本；管理员验收 → 「验收通过 · 放量」→ next 复制成 stable（先备份 .bak 可回滚）→ 全体用户用新版

**两个真实缺陷（「部署了管理员也是老版」的根因，均已核实到代码）：**

| # | 缺陷 | 证据 |
|---|------|------|
| 1 | **邮箱验证码登录不设 cookie**——只有密码登录端点设 `xy_fe=next` | api/v1/auth/router.py:199-202（密码登录 role==admin 分支）；email_login_endpoint（247-286 行）直接返回 dict，无 Set-Cookie。R1' 以来邮箱验证码是主推登录方式 |
| 2 | **cookie 1 天过期且从不续期**——max_age=86400，只有登录那一刻设一次 | 同上 202 行。登录后 token 在 localStorage 长期有效（前端不再走登录接口），cookie 到期后浏览器删掉 → nginx 分流回 stable → 老版 |

另有两个体验缺口：③管理员看新版时**应用内没有任何标识**（登录页脚有小版本号，登录后进入应用就没了）——「我在验收哪一版」不可感知；④验收文档单文件堆 5 批次全标「待验收」（已放量的 2026-11-27/11-29 批次也还躺在待验收区），「历史批次」节永远是空，验收通过后文档不显示「已验收」——**静态文档与放量动作（models.json 发布历史）没打通**。

## 二、设计（C1-C4）

### C1 管理员 cookie 补全 + 自动续期（后端）

- email-login 端点：`role == "admin"` 时与密码登录同款 Set-Cookie（从 result 取 role）
- middleware auth 层：**admin 请求的每个响应统一刷新 cookie**（Set-Cookie `xy_fe=next; Max-Age=86400; Path=/; Domain=.cjyuanai.cn`）——管理员登录一次（任何方式），之后每天用页面/API 自动续期，token 有效期内永远看 next。cookie 仅 UI 分流无安全含义（非 HttpOnly 是既有决策，nginx 要读），刷新无风险
- 放量后 next==stable 内容一致，看哪个目录无差别，无需处理

### C2 管理员应用内「验收预览」标识（前端）

- App 启动对 admin 拉 `/api/v1/admin/release`（非 admin 403 → 不显示）
- `pending_review` 时顶栏常驻小徽章：「验收预览 v\<tag\>」，悬浮提示=「你正在验收待放量版本；验收通过后在后台『版本发布』页放量全体用户，或点『退回旧版』」
- 徽章点开直达后台「版本发布」页——验收者随时知道自己看哪一版、去哪操作

### C3 验收文档分版本 + 动态「已验收」状态

**仓库结构**（单事实源不变：文档仍在仓库，状态动态计算不写文件）：

```
docs/acceptance/
├── README.md                      # 验收流程规范 + 部署三要点（不随批次变）
├── 2026-11-27-voice-batch.md      # 原 A-I 节
├── 2026-11-29-share-batch.md      # 原 J 节
├── 2026-12-09-admin-batch.md      # 原 T52-T55 节
├── 2026-12-09-cc-workspace.md     # 原 T56 节（K/L）
└── 2026-12-11-connection-batch.md # 原 T61/T62 节（M/N）
```

- **版本 tag 自动绑定**：Dockerfile.frontend 构建时取 `docs/acceptance/` 最新文件名做 tag 写入 version.json（`{"version": "build-...", "tag": "2026-12-11-connection-batch"}`）——构建上下文自带仓库，零人工维护。「当前 next 版本 ↔ 最新验收文件」自动对上
- **release.py**：status 返回 stable_tag/next_tag；promote 历史记录 tag
- **AcceptanceTab 重做**：批次列表视图——每行 tag + 状态徽章（✅ 已验收=stable_tag 及更早 / ⏳ 待验收=stable_tag 之后全部批次——**攒批部署口径（2026-12-11 用户定版：定期统一部署，一次部署覆盖自上次放量以来全部已交付批次），待验收清单=累积批次并集**），点开看该批次清单。**放量后全部自动变「已验收」**（满足用户诉求），不需要人工改文档
- 列表端点 `/api/v1/admin/acceptance/list`：后端目录列举 docs/acceptance/*.md（不接受用户路径，防穿越）；内容端点复用 agents 白名单查表模式（`acceptance-<tag>` → 目录内查表，路径由后端拼接）
- agent_docs.py 白名单「acceptance」入口改指 README.md（规范面），批次清单走 admin 端点

### C4 打包与微信推送节奏（用户委托 AI 把控）

- **打包时点**：本批代码落地后统一打一次 exe（把 T61/T62 + d91a58d 的 agent 侧改动一次收进：job_poller 末批 flush 修复、配对链路等）。本批 C1-C3 为 api/前端/nginx/文档，无 agent 侧改动，不需二次打包
- 上传服务器需管理员长令牌（`--upload` 时向用户要，或产物留 dist/versions/ 用户手动传）
- **微信推送**：整批交付节点一推（频率纪律 2026-12-10，不每子批推）

### C5 部署完成冒烟脚本（生产自动化测试，零 LLM 消耗）

- 新建 scripts/deploy_smoke.py：对生产环境（--url 参数）自动验证——首页/登录页渲染 + version.json 版本号 + **管理员登录拿 xy_fe cookie 且页面版本=待验收版**（「部署了还是老版」回归锁）+ 普通账号仍看 stable（灰度分流双端正确）+ 后台「验收规范/版本发布」两页渲染
- 管理员账号密码经参数/环境变量传入，不写死
- 对应工作流「测试关卡二」；出口码 0/1，验收前跑

### C6 端到端交付工作流文档（2026-12-11 用户定版「开发完成做测试，部署完成再来个测试，之后管理员确认没问题了再由他最终拍板」）✅ 已落地（docs-only）

- 新建 docs/workflow.md：①立项→②开发→③测试关卡一（本地三绿）→④收尾五件套→⑤推送分工→⑥打包→⑦部署→⑧测试关卡二（部署冒烟）→⑨测试关卡三（管理员人工验收）→⑩最终拍板（放量按钮即拍板动作）→⑪交付（微信推送+总结表）+ 回滚通道双通道
- CLAUDE.md 文档指针表加一行；README 无需同步（开发流程非产品面）

## 三、拍板点

| 拍板点 | 内容 | 推荐 |
|--------|------|------|
| D1 | 验收文档拆分：按版本文件（docs/acceptance/*.md）vs 单文件加状态 | 按版本文件——用户已明确「写在一起不方便」 |
| D2 | 版本 tag 来源：构建时自动取最新验收文件名 vs 人工维护 | 自动取（零人工） |
| D3 | cookie 修复：email 登录补 + admin 响应统一续期 | 补 + 续期（一次登录永久有效） |
| D4 | 应用内标识：顶栏徽章仅 admin 验收期可见 | 徽章（验收者随时知道看哪一版） |
| D5 | 打包时点：本批交付后统一打一次 exe | 本批交付后打包（一次收进全部 agent 改动） |

## 四、实施清单（拍板后开工）

1. ✅ C1：auth/router.py email-login 补 cookie（从 email_login 结果取 role）+ middleware auth 层 admin 响应统一 Set-Cookie；测试 test_release.py 补两用例（email 登录 admin 带 cookie / admin 普通请求响应带续期 cookie）
2. ✅ C2：App.tsx 顶栏徽章组件（admin 拉 /admin/release，pending_review 才显示，点击进后台版本发布）；tsc/build
3. ✅ C3：docs/acceptance/ 拆分五批次 + README 规范面；Dockerfile.frontend 写 tag 进 version.json；release.py status/promote 带 tag；新端点 acceptance/list + agents 白名单扩展；AcceptanceTab 重做列表+状态徽章；test_release.py 同步
4. ⏳ C4：build_agent.py 打包（本批交付时）
5. ✅ 文档五件套：features.md（后台管理节补验收流）/ backend-conventions.md（灰度发布节同步）/ acceptance README / 方案状态段 / 看板 T63 行 / 交接单

## 五、验证口径

- test_release.py 全绿（cookie 两新用例 + tag 口径）
- 分享/agents 文档端点回归绿
- 前端 tsc/build 绿
- 后端全量 pytest 绿
- 冒烟：admin 邮箱登录 → 响应含 xy_fe；admin 任意 API 响应含续期 cookie；/admin/release 返回 tag；acceptance/list 返回五文件
