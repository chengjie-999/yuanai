# 高并发转型过渡预案（2026-12-10 用户立项「要不要提前给项目整体做高并发的过渡备用方案，等用户暴涨后方便转型」）

## 一、结论先行（业界共识，2026-12-10 调研）

**要预案，但形态是「转型路径文档 + 低成本解耦先行」，不是提前上分布式架构。** 业界反复验证的口径：

- 「要为**实际负载提前一步**，不要为**想象中的负载提前十步**」——过早扩容（微服务/K8s/分库分表）是创业公司基础设施失败的第一死因：4 个月干 6 周的活、排障跨服务要分布式追踪、领域模型错了改不动（[cleansystemsconsulting](https://www.cleansystemsconsulting.com/blog/your-system-does-not-need-to-scale-to-a-million-users-on-day-one)、[AWS 创业指南](https://pages.awscloud.com/rs/112-TZM-766/images/STP305-Hamburg-EN.pdf)）
- 分阶段共识：**模块化单体 + 托管服务**用到 $5M ARR 左右；只读副本、服务抽取全部**按证据触发**（读 p95 > 100ms 才加读副本；团队 > 30 人才拆微服务），不是按时间表（[创始人扩容指南](https://github.com/michaelhauge/pertama-partners-resources/blob/8362f28bdbdef7e6c4b567bd394be1c3d9cea6b4/founder-scaling-guide/guides/03-tech-stack.md)）
- 判断框架（[cmeolabs](https://www.cmeolabs.com/insights/scalability-planning-early-stage-saas-products-mo8utonw)）：每项技术决策问两句——「10 倍负载下难不难改」「未来 12 个月 10 倍负载可不可能」；两问都硬才提前投。真正不可逆、值得提前投的只有：数据模型、权限边界、语言生态。

## 二、现状盘点：暴涨后真正的瓶颈排序

| # | 瓶颈 | 现状 | 转型难度 |
|---|---|---|---|
| 1 | **LLM 成本与并发**（每用户真金白银，先于任何技术瓶颈） | 已有成本护栏 + 峰谷纪律 + 余额口径单点 | 中：需 key 池/排队/缓存 |
| 2 | **长连接网关**（SSE/WS 每会话一条，单进程 uvicorn 数千连接封顶） | WS hub + SSE 桥 pending 队列全在**进程内存**——多实例必丢消息 | **T61 作业队列上线后水到渠成**（作业落 DB=云端无状态化） |
| 3 | **MySQL**（消息表无限增长 + 单实例写） | 单实例 + Alembic 幂等迁移纪律 | 低：火山 RDS 托管一步切换 |
| 4 | **静态资源/前端** | Vite 产物，已有分发体系 | 极低：TOS + CDN |

## 三、转型路径（按证据触发，不按时间表）

### 阶段 0：现在（零风险先行项，本方案落地范围）

1. **写本预案**（即本文档）+ 登记看板 T62
2. **长连接无状态化**——随 T61 完成：云端 pending 队列从进程内存 → agent_jobs 表 + Redis Streams 回传总线（选 Redis Streams 而非 Pub/Sub：订阅者掉线消息保留可重放，[SignalR 生产扩展指引](https://learn.microsoft.com/zh-cn/aspnet/core/signalr/scale) + [LambChat 双副本实测](https://github.com/yanyutin753/lambchat/blob/811d2568e055fbdd178433fe9a3636531350ad22/docs/distributed-deployment-test-report.md) 同款口径）
3. **优雅停机 + 健康检查**：gateway 关停发 close 1001 + 客户端带 jitter 指数退避（防重启雪崩 thundering herd）
4. **消息表治理**：归档策略（N 月前消息转冷表/压缩）+ 大表预警查询
5. **监控告警兜底**（launch checklist 已挂账项：数据库自动备份/监控告警——火山云监控免费额度内先接上）
6. **LLM 网关抽象**：多 provider/key 轮询 + 排队限流的接口预留（已有 provider 切换基础，补 key 池）

### 阶段 1：DAU 数百（触发=单机 FD/内存逼近、SSE 卡顿）

- 后端多实例 + nginx 粘性会话（ip_hash/一致性哈希，长连接同实例）
- Redis Streams 回传总线接通（阶段 0 已埋好）
- 火山 RDS 托管 MySQL 一步迁移

### 阶段 2：DAU 数千（触发=读 p95 > 100ms、DB CPU 持续高）

- RDS 只读副本 + 读路由（80% 查询是读）
- LLM key 池 + 队列削峰（峰谷价采购多 key）
- 消息表分表/归档自动化

### 阶段 3：DAU 数万（触发=网关单机极限、团队规模）

- 长连接网关独立服务（专用实例，按 FD/TCP 缓冲调优，[SignalR 网关容量口径](https://learn.microsoft.com/zh-cn/aspnet/core/signalr/scale)：连接型服务按每网关资源扩展，与请求吞吐无关）
- 服务抽取只做有证据的部分（billing/通知类），不铺开微服务
- 火山托管 Redis 集群 / 消息队列（企业级托管，符合选型偏好）

## 四、拍板点

- **D1 预案形态**：转型路径文档 + 阶段 0 六项先行（推荐，业界共识）/ 现在就上多实例+Redis / 只写文档不动代码
- **D2 阶段 0 执行时机**：随 T61 批次一并做（推荐，长连接无状态化是 T61 的自然延伸）/ 单独一批后置
- **D3 回传总线**：**MySQL 轮询先行（执行口径，2026-12-10 拍板时调整）**——T61 agent_jobs/events 表本身就是总线，单实例零新依赖、部署零新增；Redis Streams 挂账到阶段 1 多实例触发时再上（业界「提前一步不提前十步」+ 部署收敛纪律）

## 五、状态

✅ **已拍板（2026-12-10 用户「注意峰谷，谷时再统一开工」——与 T61 合并为统一批次，D1/D2 全按推荐，D3 调整为 MySQL 先行、Redis Streams 挂账阶段 1）**：执行计划已登记（#57 阶段 0 先行项 / #58 验证收尾），与 T61（#53-#56）一起在谷时（18:00 后）统一开工。

🛠 **阶段 0 六项落地（2026-12-10，同一批次）**：

| # | 项 | 落地 |
|---|---|---|
| 1 | 本预案 | 本文档 + 看板 T62 |
| 2 | 长连接无状态化 | 随 T61：agent_jobs/agent_job_events 落库（队列=DB，进程重启不丢） |
| 3 | 优雅停机 + 健康检查 | api/main.py lifespan：清扫器收尾 + 全部 WS close 1001（router.close_all_ws）；客户端 jitter 退避 `[backoff, 1.5×backoff]`（job_poller.py，实测：后端重启 20s 内设备自动恢复轮询） |
| 4 | 消息表治理 | 迁移 0046 `ai_chat_archive` 冷表 + `scripts/archive_messages.py`（按「N 月无活动会话」整体归档、默认演练、--apply 才动、按 id 段分批、ODKU 幂等）+ 读路径 db.get_chats 热冷合并（归档/复活会话回看无感）+ /health 大表预警（CHAT_TABLE_WARN_ROWS=500 万） |
| 5 | 监控告警兜底 | /health 扩展：DB 连通 + ai_chat/archive 行数 + 作业积压（60s 缓存防监控高频重查询），超阈值 degraded——火山云监控拉本端点配置告警 |
| 6 | LLM key 池预留 | lc.py `get_provider_keys`（env `{PROVIDER}_API_KEYS` 逗号池 + 存储单 key 去重保序）+ `KeyRotator`（pick/mark_failed 接口占位）——阶段 2 启用轮询/摘除，现行为不变 |
