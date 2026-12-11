# 云边连接 v2 重构（2026-12-10 用户立项，待拍板）

> 用户原话：「现在云端和本地的连接方式我感觉不太好，复杂臃肿耦合高又不灵活。有没有更好的重构方案，使得连接既简单又稳定又能相互独立又灵活的，甚至可随意更改绑定的方案。这安装码我总觉得不太行」。

## 一、现状盘点（痛点证据）

| # | 痛点 | 证据 |
|---|---|---|
| 1 | **每加一个功能，三处各改一遍**：云端 RPC 调用 + WS 消息类型 + 本地 handler。T26 工作台/T36 斜杠命令/T37 工作目录/T41 截图/T56 项目五轮功能，各自在云端 hub 和本地 ws_client 里新增了消息类型和 pending 队列 | `api/v1/agent/router.py` 1116 行（hub+pending+各功能 `_xxx_ws_call`）；`agent/ws_client.py` 470 行（8 类消息分发：hello/chat_request/stop_request/workspace_request/list_commands/get_cwd/set_cwd/take_screenshot/create_project/switch_project） |
| 2 | **长连接状态全在内存，稳定性靠调参**：心跳 20s/超时 10s（2026-11-08 合盖断连修复）、睡眠唤醒半开 TCP、重连退避 1-60s、401/403 特殊分支。云端重启或网络抖动，在途请求全部挂起 | ws_client.py 心跳注释、`RECONNECT_MIN/MAX` |
| 3 | **桥接逻辑长在聊天路由里**：云端聊天与本地执行紧耦合，两处 `forward_to_agent` 调用点 | `api/v1/chat/router.py` 1040-1304、1493-1519 |
| 4 | **安装码方向反了**：网站后台/自服务签发 `YUAN-XXXX-XXXX` → 下载带码 exe 或拷码到本地 → 本地输入消费。码是裸凭证（S3.5 防枚举），换绑=解绑+取新码+重走一遍 | `api/v1/agent/router.py:345`（消费）、`597`（自取）、`agent/bootstrap.py:86`（文件名带码） |

## 二、业界基准对照（2026-12-10 调研）

| 方案 | 连接模型 | 配对 | 代表产品 | 结论 |
|---|---|---|---|---|
| **GitHub Actions 自托管 runner** | 纯 HTTPS **长轮询**（挂起 ~50s，无任务回 202），仅出站连接；作业队列：60s 无人认领重新排队、离线排队最长 24h、执行中 60s renew | 一次性注册 token → 持久凭据落盘，之后零交互 | GitHub Enterprise Server / ARC | **「云控本地执行」的行业标准**：队列+长轮询，无入站端口、无心跳调参 |
| **OAuth Device Flow（RFC 8628）** | — | **设备显示短码+网址，用户在已登录的网站上输码**，设备轮询拿 token（码 15 分钟过期、5s 间隔） | GitHub CLI（默认）、VSCode tunnel、Coder、AWS/Azure CLI | 身份在网站侧已验证，方向与我们现状相反——**码从本地「长」出来，用户在网站输入一次** |
| **VSCode Remote Tunnels** | 本地出站隧道，云端经服务侧访问 | GitHub 账号登录配对，无码 | vscode.dev | 配对=登录态，用户零感知 |
| **MQTT（IoT 标准）** | broker 中介发布订阅：真推送、QoS、LWT 离线感知、通配订阅 | 设备凭据 | Azure IoT Hub（推荐 MQTT）、EMQX、火山托管 MQTT | 千万设备规模的收益；**个人规模（每用户 1-2 设备）不抵 broker 运维成本**，Azure 指南同时写明 HTTP 轮询对小规模「最简单」 |
| 现状（WS 自定义协议） | 长连接+内存 pending 队列 | 安装码 | 小元 AI | 每功能三处改、状态全内存、码方向反 |

**共识**：云控本地执行 = 作业队列 + 长轮询（GitHub runner）；配对 = 设备码在网站侧输（身份已验证）；MQTT 留给设备海量场景。

## 三、方案设计

### A（推荐）HTTP 作业队列 + 设备码配对

```
云端（作业队列=一张表）                本地（排队取活）
─────────────────────               ─────────────────
agent_jobs 表                        Agent 启动
  kind / payload / status /          └→ GET /agent/jobs/poll?device=xx
     attempts / taken_at / timeout      （挂起 ~45s；云端有活→立即返回作业
  各功能 = kind 枚举（chat_request/     云端无活→202 挂起等待）
  stop_request/cwd_query/screenshot/   └→ 认领（POST /jobs/{id}/claim）
  project_create/list_commands/…）     └→ 执行（复用现有 orchestrator，
                                           零重写——ChatRequest 从 WS 消息
                                           换成 job payload）
                                        └→ 回传：流式=分块上传
                                           POST /jobs/{id}/stream；
                                           非流式=POST /jobs/{id}/result
```

- **简单**：纯 HTTPS+JSON，一张作业表，无自定义帧协议；心智模型=「排队取活干」。
- **稳定**：离线=作业排队（10 分钟超时自动失败+前端人话提示）；断网=下轮轮询自然恢复；云端重启=DB 队列不丢；**每次轮询即存活证明**，心跳/半开 TCP/重连退避全部消失。
- **独立**：契约=作业 schema，两侧内部自由演进；加新能力=加一个 kind，只动 payload schema。
- **灵活/换绑**：绑定=设备 token；网站「我的设备」页解绑→换账号/换机器=重新配对；多设备=每设备独立队列。
- **配对（替换安装码）**：本地首启显示「配对码 6 位 + cjyuanai.cn/device」（15 分钟过期）；用户在**已登录的网站**输码 → 云端绑定 → 本地轮询拿 agent_token。方向与现状相反：不需要把码从网站拷到本地，也不需要后台取码。
- **迁移**：双协议并存过渡——WS 端点保留一至两个版本（agent_id + Bearer 同凭证），老客户端平滑；新客户端直接走作业队列。

### B MQTT broker（火山托管 MQTT）

真推送 + QoS + LWT 离线感知 + topic 通配订阅。代价：broker 部署/证书运维 + 客户端库重写 ws_client + 云端订阅侧重写。个人规模（每用户 1-2 设备）收益不抵运维成本，Azure 指南明确小规模 HTTP 更简单。

### C WS 协议收敛（现状改良）

通用 envelope `{id, kind, payload}` 消除「每功能加消息类型」，但长连接状态/心跳/半开 TCP/内存 pending 队列仍在——只减臃肿，不治稳定性。

## 四、拍板点

- **D1 连接方案**：A HTTP 作业队列（推荐，GitHub runner 同款）/ B MQTT / C WS 收敛
- **D2 配对方式**：设备码（网站侧输码，推荐，RFC 8628 同款）/ 保留安装码改良
- **D3 迁移策略**：双协议并存过渡（推荐，老客户端平滑）/ 硬切换（老 Agent 全部失效需重装）
- **D4 落地范围**：连接层 + 配对 + 换绑一批全做（推荐，两者同源）/ 先连接后配对分两批

## 五、风险与对策

| 风险 | 对策（业界教训） |
|---|---|
| 流式延迟：轮询模型的回传天然多一跳 | 分块上传（~200ms 批）补偿；GitHub runner 同款做法 |
| 长轮询半开：「TCP 活着、应用层死了」（GitHub stuck-slot bug 同款） | 服务端轮询硬超时（45s 挂起上限）+ 客户端 open_timeout，两侧到点即断 |
| 作业丢失（认领后掉线） | attempts 上限 3 + 10 分钟超时重排队（GitHub 60s/3 次同款口径） |
| 设备码钓鱼（RFC 8628 已知弱点） | 本场景验证网址=自家网站且用户已登录，风险远低于公开 client_id 场景；配对码 15 分钟过期 + 5 次错误锁定 |

## 六、状态

✅ **已拍板（2026-12-10 用户「可以」，D1-D4 全按推荐）**：执行计划已登记（#53 云端作业队列 / #54 本地取活客户端 / #55 设备码配对 / #56 双协议过渡+验证收尾），按「批准先登记、执行另说」纪律待开工。

🛠 **C1-C4 已落地（2026-12-10 谷时统一开工）**：

| 子项 | 落地 | 验证 |
|---|---|---|
| C1 作业队列 | agent_jobs/agent_job_events 表（迁移 0045）+ jobs.py 四端点（poll 45s 挂起/claim/stream/result）+ 清扫器（10min 超时重排 3 次/7 天保留） | test_agent_jobs 绿 + 真机轮询 |
| C2 本地取活客户端 | job_poller.py（作业轮询器：认领即继续轮询并发执行、流式攒批回传、连接异常重排队防丢）+ ws 回退通道 | test_job_poller 绿 + #54 真机迁移（WS 连接消失、jobs/poll 200） |
| C3 设备码配对 | 后端 pairing.py 5 端点（init 行复用轮换码/poll 五态/confirm 消费/unbind 作废/devices 清单）+ 本地 agent/pairing.py + CLI 横幅 + tray 配对卡 + /device 页面 + AgentPage 设备列表/解绑 | 后端 15 测 + 本地 5 测绿 + CLI 全链路 E2E（配对码→模拟网站确认→bound 落盘→设备上线） |
| C4 双协议并存 | 老 WS 端点原样保留（/ws/agent/{id} 同凭证）；pending 队列单一事实源迁 jobs.py（router `_pending` 别名兼容旧引用）；路由按在线状态分流（jobs.is_job_online → 作业 RPC，否则 WS pending） | 196 项 agent 回归绿 + E2E 20 绿 + tsc/build 绿 |
