# 语音双源（DeepSeek+豆包）+ AI 自主切换音色/智能体（2026-12-10 用户立项）

> 用户原话：「之前豆包语音还有残留吗？没有删吧？可以在 DeepSeek 语音的基础上，把豆包语音再加上，这样选择会多一点。AI 可以自主切换，选择哪个音色？AI 也可以自主切到小元或者是 CC」。

## 一、豆包语音残留核实（回答用户之问）

**没删，两处都在：**

| 链路 | 现状 |
|---|---|
| 气泡朗读 TTS | 豆包旧链路完整保留为 `gen_volcano` 分支（api/v1/voice/router.py:402，逐行 JSON+base64 分片，12 个音色已实测有效）——env `VOICE_TTS_PROVIDER=volcano` 切换即用；默认 DeepSeek（2026-11-14 拍板换源修读不全） |
| 语音通话（RTC） | **本身就是豆包语音**：火山 RTC + 豆包 ASR + 豆包 TTS（VOICE_TTS_VOICE_BOT=少年梓辛）+ Ark LLM |

**但发现一个真实退化**：DeepSeek TTS 只有 stella/tide 两音色，代码里 `speaker if speaker in ("stella", "tide") else "tide"` 把 AGENT_VOICE_MAP 的豆包音色名全收敛成 tide——**当前 6 个 Agent 实际全员同音色**。用户设置页「语音音色」卡选的每 Agent 音色（少年梓辛/小鹤/开朗弟弟…）在 DeepSeek 链路上全部失效。

## 二、业界基准（2026-12-10 调研）

| 维度 | 基准 |
|---|---|
| 音色规模 | 火山豆包语音 **130+ 音色**（seed-tts-2.0 配 `*_uranus_bigtts` 系列；O2.0/SC2.0 复刻音色）；音色切换=请求时指定 speaker（StartSession TTS 配置） |
| 智能体+音色切换 | 豆包 RTC AI 聊天机器人（2026-03）明确支持**音色切换 + 智能体切换**——切智能体=换人设+换音色（我们 AGENT_VOICE_MAP 同构） |
| 多音色混用 | littlewhitebox 支持一条回复不同段落不同音色 |
| 共识 | 音色是用户设置项；per-agent 差异化=智能体各自绑定音色；**AI 运行时自主选音色业界无先例** |

## 三、设计（C1-C3）

### C1 双源音色注册表
`VOICE_PROVIDERS = {deepseek: [stella, tide], volcano: [12 个已实测豆包音色]}`；TTS 端点 speaker 参数带 provider 前缀（`volcano:zh_female_xiaohe_uranus_bigtts` / `deepseek:stella`），解析前缀分流 gen_deepseek / gen_volcano（**gen_volcano 已存在，零重写**）。AGENT_VOICE_MAP 值升级为带前缀音色，未知回退默认。

### C2 设置页音色卡升级
每 Agent 下拉分两组（DeepSeek 2 个 / 豆包 12 个），恢复 per-agent 差异化（小元=少年梓辛、分析=小鹤…）；可选「试听」按钮（合成短句播放，业界豆包控制台同款）。

### C3 语音通话智能体切换
StartVoiceChat 已按 chat_mode 换人设（work/entertainment，E5）。「切到 CC」=通话后端换成本地 CC 桥接（语音流↔桥接全链路，大工程）。

## 四、拍板点

- **D1 音色范围**：DeepSeek 2 + 豆包 12 已实测（推荐，双源都留）vs 只豆包
- **D2「AI 自主切换音色」语义**：
  - a) **per-agent 固定差异化**（推荐）——每 Agent 绑死各自音色，AI 答谁的话就用谁的音色，用户设置页可改；
  - b) 用户语音/文字指令切换（「换个女声」→ LLM 解析改音色）；
  - c) 模型运行时自选音色（业界无先例，不推荐）
- **D3「AI 自主切到小元或 CC」范围**：
  - a) **文本对话自主路由**（推荐先做）——主对话中 AI 判断任务需要本地能力时自动走 CC 桥执行（T57 按需推荐的深化：从「推荐装」到「装了就直接用」）；
  - b) 语音通话切后端（小元 Ark ↔ 本地 CC，语音流桥接大工程，挂账）

## 五、状态

✅ **已落地（2026-12-10，拍板 D1-D3 全按推荐）**：

- **C1 双源注册表**：`yuanai_core/pure/voice_providers.py`（VOICE_PROVIDERS 14 音色 + 中文名 + `parse_speaker` 前缀解析/裸名自动识别/未知回退 + `is_valid_speaker` 管理端严格校验 + `voice_options` 前端单一事实源）；`/voice/tts` 重构为 `_tts_response` 共用链——按 speaker 逐请求分流 DeepSeek/豆包，豆包凭据缺失自动回退 DeepSeek tide；`_DEFAULT_AGENT_VOICE_MAP` 恢复 e4a1b69 per-agent 差异化（豆包前缀 6 角色 5 音色：小元=少年梓辛、分析=小鹤、采集=开朗弟弟、自动化=清新女生、CC=阳光青年）；顺带修复 `reload_voice_config` 默认音色漂移（zh_female_xiaohe 残留 → tide）。
- **C2 管理端音色卡**：后台 ModelsTab 新增「Agent 音色分配」卡（T23-P0 口径：admin 专属）——每 Agent 下拉 14 音色（DeepSeek/豆包 前缀分组标注）+ 试听按钮（POST /voice/preview 与朗读同一流式帧协议，前端 `voicePreview` 复用 `_voiceStream` 零重复）；GET /auth/agent-voices 下发 options、PUT 改注册表校验（替换 stella/tide 白名单）。
- **C3a 文本对话自主路由**：链核实已存在（N3 auto 桥接 → 意图 delegate_claude/delegate_all → 统筹加载 CC 委派工具 → `_tool_sender` 事件 sender=claude 可见可闻）——补回归锁 4 项（意图加载/闲聊兜底组/托盘开关禁用/sender 归属）+ 默认音色表差异化锁 1 项。
- **挂账**：C3b 语音通话切后端（小元 Ark ↔ 本地 CC，语音流桥接大工程）；D2b 用户指令切音色。

验证：test_voice_providers.py 14 项 + test_orchestrator_intent.py 新增 4 项 + P0 音色测试扩双源 48 绿；前端 tsc/build 绿；全量 pytest / E2E 随批次空闲档执行。
