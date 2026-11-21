# 网站双面接口方案（2026-11-20 用户立项：给人看 + 给智能体看）

**状态**：✅ 已落地（2026-11-21）：`api/v1/agent_docs.py` 端点（公开白名单 readme/claude/terminal-guide + todo 凭据校验双通道：admin JWT 或设备凭据绑定 admin）+ `frontend/public/llms.txt` 静态索引 + MCP `project_docs`/`project_todo` 两工具；测试 test_agent_docs.py 8 项 + test_mcp_server 补 4 项，冒烟全通。
**用户原话**：网站一方面给人看（现状，贴合人类使用习惯）；一方面给智能体看（贴合智能体爬虫阅读）——智能体主要获取：项目说明、沉淀的规范经验教训、用户待办任务（**权限控制**）。与知识星球愿景、项目整体愿景（智能体发现与调用 + 跨系统执行）同构。

## 一、选型（能用现成的不自己研发）

- **llms.txt 标准**（llmstxt.org，2025-2026 AI 爬虫事实标准——Claude/GPT/Perplexity 等普遍支持）：站点根 `/llms.txt`，markdown 索引，链接指向各资源 markdown 直链
- **白名单文档端点** `/agents/{name}.md`：FastAPI 读仓库文件（README/CLAUDE.md/docs/*），`Content-Type: text/markdown; charset=utf-8`
- **MCP 集成**：mcp_server 加 `project_docs`/`project_todo` 工具——CC 终端一句话拉云端最新文档/待办（大方向闭环）

## 二、内容与权限分层

| 内容 | 智能体 URL | 权限 |
|------|-----------|------|
| 项目说明（README.md） | `/agents/readme.md` + llms.txt 索引 | 公开（GitHub 本就公开） |
| 规范/经验/教训（CLAUDE.md） | `/agents/claude.md` | 公开 |
| 终端指南 / 关联文档 | `/agents/terminal-guide.md` 等白名单 | 公开 |
| **开发待办（todo-2026-11.md）** | `/agents/todo.md`（凭据） | **设备凭据 + 绑定 admin**；不公开、llms.txt 只标注「需凭据」 |

## 三、实现清单

1. 后端 `api/v1/agent_docs.py`：白名单文件名 → 仓库文件读取（路径穿越防护：basename + 白名单字典映射）→ text/markdown 响应；`/agents/todo.md` 分支校验（X-Agent-Id/Secret → 绑定用户 role==admin 或 admin JWT）——middleware 放行白名单登记
2. `frontend/public/llms.txt` 静态索引（含「待办需凭据」说明）；robots.txt 无需改（AI 爬虫默认爬）
3. MCP：`project_docs(kind)`（公开文档，直读站点端点）+ `project_todo()`（带设备凭据）——测试 2 项
4. 测试：白名单/越权 403/路径穿越拒绝/content-type/middleware 放行

## 四、单事实源纪律

规范/教训/待办的唯一事实源仍是仓库文件（README/CLAUDE.md/plans/）——智能体端点只是「读同一份文件的另一个渲染面」，改一处两端同步，不复制不漂移。与知识星球「文件为王 + 云边协同」原则一致。

## 五、挂账

- todo 增量 diff（智能体只拉变更）——初期全量即可，量大再切
- /docs 已有 API 文档页（人类面），智能体面 markdown 版本可后补
