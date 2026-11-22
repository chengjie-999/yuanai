# UI/配色升级方案（2026-11-22 立项，用户「搜一下能不能升级 UI 和配色」）

**状态**：🔍 调研完成，方案待拍板（选项 A 推荐）。
**调研**：三组检索（2026 设计趋势 / AI 产品界面演进 / OKLCH 色彩系统），关键结论：

1. **2026 主流审美 = 「单色画布 + 一个强调色」**（Linear/Vercel 参照）：单一 accent 克制使用、1px hairline 边框、6-10px 圆角、动效克制——项目现状已大体符合（用户 2026-10-18 拍板的克制分层原则踩在趋势上）
2. **OKLCH 成为行业默认色彩空间**（shadcn/Linear 已迁移）：感知均匀、深色「派生而非反转」、gamut 安全。**但项目有微信 X5 老内核纪律（inset/dvh 都踩过坑）——oklch 需 Chromium 111+，X5 老内核不支持，硬切=老内核用户色彩全崩。否决全量迁移；`@supports` 渐进增强成本高收益低，也不做**
3. **纯黑淘汰、纯白淘汰**：暗色用「ambient ground」深夜蓝（项目 #0b1220 已符合）；亮色 2026 转向**暖白**（Pantone 2026 年度色 Cloud Dancer #FAFAF8 系）——项目 #f8fafc 冷白可微调升级
4. **深色卡片用背景位移抬升、不用阴影**（hairline 边框亮度 ≥ 背景 +0.05L）——项目已有雏形，可系统化
5. **2026 反例教训（Claude 焕新 UI 遭用户抗议）**：大改失去产品温度=灾难——**渐进升级、保留品牌渐变蓝定版（用户拍板过）**，只动辅助色/微交互/聚焦态

## 方案选项

### 选项 A（推荐）：渐进升级——保留品牌定版，升级 2026 细节

1. **亮色暖白化**：`--bg-primary` #f8fafc → #fafaf8（暖白，Cloud Dancer 方向）；`--bg-secondary`/`--header-bg` 同族微调；营销页豁免
2. **聚焦环**：输入框/按钮 focus 加 accent 2px ring + 4-8% 淡光晕（2026 通用交互提升，移动端触控友好）
3. **深色卡片 elevation 系统化**：浮层/弹层/下拉用 lighter fill（bg-tertiary 已存在，补 `--bg-elevated` 变量 + 应用层替换）
4. **状态色能量对齐**：success/warning/danger 明暗两套按同一亮度级重调（家族化——与主色同能量，视觉成体系）
5. **hairline 统一**：边框 1px 全线统一（现在 border/border-light 两档已有，收敛使用规范）
6. **微交互补齐**：卡片 hover 提升 0.15s、分段开关切换动画（T10 挂账合流，0.12-0.18s 规范内）

预期：观感「更现代更精致」但用户零学习成本；改动集中在 index.css 变量 + 少量组件样式；风险低（变量替换，逐项 tsc/build/目测）。

### 选项 B（否决）：OKLCH 全量 token 化

三层架构（primitive/semantic/component）+ oklch() 值 + `light-dark()` 函数。**否决理由**：微信 X5 老内核不支持 oklch/light-dark()，违反「适配而非对抗」纪律；收益（感知均匀）在项目规模下不显著。

### 选项 C（最小）：只做 ① 暖白 + ② 聚焦环

半天工作量，风险最低；其余挂账。

## 建议

拍板 **A**（含 T10 模式切换动画合流做）；一次会话完成（纯前端，变量级改动 + 逐页目测）；验收=亮暗双主题过一遍主要页面截图对照。

## 关联

- 事实源：`docs/ui-conventions.md`（现有 UI 规范/色板表）、CLAUDE.md 配色节
- 调研来源（2026-11-22 检索）：design-trends-2026（goodbarber）、AI-native-app-ui-trends-2026（tekural）、OKLCH token 实践（designtools/atifc 等）
