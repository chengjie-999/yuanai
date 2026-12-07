# T46 异步韧性修复批次（2026-12-07）

> 用户四诉求（2026-12-07 对话原文）：「如果在 AI 回复的过程中，我切换了页面，然后这一轮的对话内容就会消失，然后 AI 也不会继续生成。用户在切换页面时，AI 也应该异步生成吧。而且在点击放大它生成的 HTML 页面时，HTML 页面点击叉号关闭，会陆续显示上下文中其他对话的 HTML 页面。要全部点叉号才能将页面关闭回到对话。点叉应该直接回到对话才行，才合理吧？自由复制只能选择没有复制功能。处理一下异步、多线程、多进程和高并发问题吧」

## 根因与修复

| # | 问题 | 根因 | 修复 |
|---|------|------|------|
| 1 | 切换页面丢对话 + AI 停止生成 | 生成跑在 StreamingResponse 生成器里——整页刷新/切页杀掉在途 fetch → uvicorn 取消请求任务 → 生成器死亡 → LLM 中断且无落库（前端只在 done 时落库）。另有 8 处 `<a href>`/`location.href` 整页刷新导航放大触发面 | ①**生成与 SSE 中继解耦**（router.py）：生成=独立 asyncio 后台任务 + asyncio.Queue 缓冲，中继生成器只转发——断开只死中继、生成跑完；done 帧送达握手（yield 完成才置位）+ 5s 未送达**断连兜底落库** `_persist_orphan_turn`（确定性 msg_id 幂等 + 尾部指纹守卫 + savepoint 唯一索引兜底 + turn 全局显式计算）②**SPA 导航加固**：8 处整页刷新导航全改 `<Link>`/`useNavigate` |
| 2 | HTML 查看器点叉逐层弹历史 HTML | window 'message' 是广播——InlineHtmlFrame 监听 `__yuanZoom` 未校验来源，任一块 iframe 的放大消息让所有已挂载块同时弹查看器 | `e.source === iframeRef.current?.contentWindow` 只认本块 |
| 3 | 自由复制只能选中不能复制 | userSelect:text 只放行系统选区，微信 X5 等环境系统选词工具条无复制项 | selectionchange/touchend/mouseup 跟踪气泡内选区 → 非空浮出「复制所选」chip（copyText + 1.5s 已复制反馈）；补 assistant 气泡缺失的「结束自由复制」chip |
| 4 | 异步/多线程/高并发 | 与前三条同源——切页丢对话=短连接杀长生成的并发模型缺陷；本地 Agent 侧 WS/线程池/限流既有架构本轮核实无新缺陷 | 云端侧解耦架构（#1）+ 既有 WS 队列/线程池保持 |

## 验证

- 单测：test/test_orphan_save.py 5 项（确定性 id / 尾部指纹幂等 / turn 递增 / 会话缺失静默 / 空文本兜底）
- E2E：17 绿 1 skip（导航定位全量 a[href] 锚定——公告条动态文案吞裸 text= 定位的级联失败修复，教训 lessons #23 补记）
- 后端全量回归 + 前端 tsc/build 绿

## 挂账

- 残余竞态：断连兜底先落库、客户端保存晚到（#28 重试叠加时序）可能重复一轮——概率极低，已在 `_persist_orphan_turn` docstring 记录口径
- SSE 主动重连仍挂账（T16 批次 2 已有口径：消息无 id 无幂等键前不做，本批兜底落库进一步缓解了断连损失）

## 状态

✅ 已落地（2026-12-07，单 commit：后端解耦+兜底落库 + 8 处 SPA 导航 + 查看器来源校验 + 自由复制 chip + E2E 加固 + 文档同步）
