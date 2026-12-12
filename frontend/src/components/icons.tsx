/* ============================================================
   共享图标库 — 手写内联 SVG stroke（lucide 风格，零图标库）
   UI 规范：能用图标表达的控件不用文字，语义文字放 title/aria-label
   用法：<SendIcon size={16} /> 随 currentColor 着色
   ============================================================ */

import type { CSSProperties, ReactNode } from 'react'

export interface IconProps {
  size?: number
  style?: CSSProperties
  className?: string
}

const Svg = ({ size = 16, style, className, children }: IconProps & { children: ReactNode }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
    strokeWidth={2} strokeLinecap="round" strokeLinejoin="round"
    style={style} className={className} aria-hidden="true">{children}</svg>
)

/* 终端（P2 对话内嵌终端面板） */
export const TerminalIcon = (p: IconProps) => <Svg {...p}><polyline points="4 17 10 11 4 5" /><line x1="12" x2="20" y1="19" y2="19" /></Svg>

/* 放大查看（2026-12-12 代码块缩小版：迷你条点击弹大视图） */
export const MaximizeIcon = (p: IconProps) => <Svg {...p}><path d="M8 3H5a2 2 0 0 0-2 2v3" /><path d="M21 8V5a2 2 0 0 0-2-2h-3" /><path d="M3 16v3a2 2 0 0 0 2 2h3" /><path d="m21 16 0 3a2 2 0 0 1-2 2h-3" /></Svg>

/* 目录/菜单（三横线，移动端侧栏开关 P5） */
export const MenuIcon = (p: IconProps) => <Svg {...p}><line x1="4" x2="20" y1="6" y2="6" /><line x1="4" x2="20" y1="12" y2="12" /><line x1="4" x2="20" y1="18" y2="18" /></Svg>

/* 更多（⋯ 三点横排，气泡操作折叠子面板 T37-C8） */
export const MoreHorizontalIcon = (p: IconProps) => <Svg {...p}><circle cx="5" cy="12" r="1" /><circle cx="12" cy="12" r="1" /><circle cx="19" cy="12" r="1" /></Svg>

/* 复制（终端命令复制按钮） */
export const CopyIcon = (p: IconProps) => <Svg {...p}><rect width="14" height="14" x="8" y="8" rx="2" ry="2" /><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2" /></Svg>

/* @提及（群聊定向） */
export const AtSignIcon = (p: IconProps) => <Svg {...p}><circle cx="12" cy="12" r="4" /><path d="M16 8v5a3 3 0 0 0 6 0v-1a10 10 0 1 0-4 8" /></Svg>

/* 图钉（置顶主对话） */
export const PinIcon = (p: IconProps) => <Svg {...p}><path d="M12 17v5" /><path d="M9 10.76a2 2 0 0 1-1.11 1.79l-1.78.9A2 2 0 0 0 5 15.24V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.76a2 2 0 0 0-1.11-1.79l-1.78-.9A2 2 0 0 1 15 10.76V6h1a2 2 0 0 0 0-4H8a2 2 0 0 0 0 4h1z" /></Svg>

/* 旗帜（举报 C7 投诉机制） */
export const FlagIcon = (p: IconProps) => <Svg {...p}><path d="M4 15s1-1 4-1 5 2 8 2 4-1 4-1V3s-1 1-4 1-5-2-8-2-4 1-4 1z" /><line x1="4" x2="4" y1="22" y2="15" /></Svg>

/* 归档（主对话转为普通对话 #17） */
export const ArchiveIcon = (p: IconProps) => <Svg {...p}><rect width="20" height="5" x="2" y="3" rx="1" /><path d="M4 8v11a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8" /><path d="M10 12h4" /></Svg>

/* 星光（AI 自动生成昵称 2026-10-31） */
export const SparklesIcon = (p: IconProps) => <Svg {...p}><path d="M9.937 15.5A2 2 0 0 0 8.5 14.063l-6.135-1.582a.5.5 0 0 1 0-.962L8.5 9.936A2 2 0 0 0 9.937 8.5l1.582-6.135a.5.5 0 0 1 .963 0L14.063 8.5A2 2 0 0 0 15.5 9.937l6.135 1.581a.5.5 0 0 1 0 .964L15.5 14.063a2 2 0 0 0-1.437 1.437l-1.582 6.135a.5.5 0 0 1-.963 0z" /></Svg>

/* 喇叭公告（更新公告 2026-10-31） */
export const MegaphoneIcon = (p: IconProps) => <Svg {...p}><path d="m3 11 18-5v12L3 14v-3z" /><path d="M11.6 16.8a3 3 0 1 1-5.8-1.6" /></Svg>

/* 喇叭（自动朗读开关） */
export const SpeakerIcon = (p: IconProps) => <Svg {...p}><path d="M11 5 6 9H2v6h4l5 4V5Z" /><path d="M15.54 8.46a5 5 0 0 1 0 7.07" /><path d="M19.07 4.93a10 10 0 0 1 0 14.14" /></Svg>

/* 喇叭静音（自动朗读关闭态） */
export const SpeakerOffIcon = (p: IconProps) => <Svg {...p}><path d="M11 5 6 9H2v6h4l5 4V5Z" /><line x1="22" x2="16" y1="9" y2="15" /><line x1="16" x2="22" y1="9" y2="15" /></Svg>

/* 回形针（上传附件） */
export const PaperclipIcon = (p: IconProps) => <Svg {...p}><path d="m21.44 11.05-9.19 9.19a6 6 0 0 1-8.49-8.49l8.57-8.57A4 4 0 1 1 18 8.84l-8.59 8.57a2 2 0 0 1-2.83-2.83l8.49-8.48" /></Svg>

/* 左侧栏面板 */

/* 加号（新建） */
export const PlusIcon = (p: IconProps) => <Svg {...p}><path d="M5 12h14" /><path d="M12 5v14" /></Svg>

/* 减号（缩小） */

/* 垃圾桶（删除） */
export const TrashIcon = (p: IconProps) => <Svg {...p}><path d="M3 6h18" /><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6" /><path d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2" /></Svg>

/* 叉（关闭/取消） */
export const XIcon = (p: IconProps) => <Svg {...p}><path d="M18 6 6 18" /><path d="m6 6 12 12" /></Svg>

/* 云（云端模式） */

/* 显示器（本地 Agent） */
export const MonitorIcon = (p: IconProps) => <Svg {...p}><rect width="20" height="14" x="2" y="3" rx="2" /><line x1="8" x2="16" y1="21" y2="21" /><line x1="12" x2="12" y1="17" y2="21" /></Svg>

/* 显示器关闭（离线） */
export const MonitorOffIcon = (p: IconProps) => <Svg {...p}><path d="M17 17H4a2 2 0 0 1-2-2V5c0-1.1.9-2 2-2h16" /><path d="m22 15-5-5" /><path d="m9 18 1 3h4l1-3" /><path d="m2 2 20 20" /></Svg>

/* 终端（Claude Code） */

/* 左/右箭头（收起展开） */
export const ChevronLeftIcon = (p: IconProps) => <Svg {...p}><path d="m15 18-6-6 6-6" /></Svg>
export const ChevronRightIcon = (p: IconProps) => <Svg {...p}><path d="m9 18 6-6-6-6" /></Svg>

/* 对话框（对话） */

/* 盾牌（管理） */

/* 齿轮（设置） */

/* 钥匙（修改密码） */

/* 退出登录 */

/* 首页（房子） */

/* 用户（关于我们） */

/* 登录（进入） */

/* 柱状图（分析面板） */
export const BarChartIcon = (p: IconProps) => <Svg {...p}><line x1="12" x2="12" y1="20" y2="10" /><line x1="18" x2="18" y1="20" y2="4" /><line x1="6" x2="6" y1="20" y2="16" /></Svg>

/* 机器人（自动化面板） */
export const BotIcon = (p: IconProps) => <Svg {...p}><path d="M12 8V4H8" /><rect width="16" height="12" x="4" y="8" rx="2" /><path d="M2 14h2" /><path d="M20 14h2" /><path d="M15 13v2" /><path d="M9 13v2" /></Svg>

/* 剪贴板（面板通用） */
export const ClipboardIcon = (p: IconProps) => <Svg {...p}><rect width="8" height="4" x="8" y="2" rx="1" ry="1" /><path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2" /></Svg>

/* 返回（左箭头） */
export const ArrowLeftIcon = (p: IconProps) => <Svg {...p}><path d="M19 12H5" /><path d="m12 19-7-7 7-7" /></Svg>

/* 对勾（保存/确认） */
export const CheckIcon = (p: IconProps) => <Svg {...p}><polyline points="20 6 9 17 4 12" /></Svg>

/* 麦克风（语音） */

/* 下载 */
export const DownloadIcon = (p: IconProps) => <Svg {...p}><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" /><polyline points="7 10 12 15 17 10" /><line x1="12" y1="15" x2="12" y2="3" /></Svg>

/* 添加用户 */

/* 解锁（解冻/解绑） */

/* 雪花（冻结） */

/* 刷新 */
export const RefreshIcon = (p: IconProps) => <Svg {...p}><path d="M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8" /><path d="M21 3v5h-5" /><path d="M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16" /><path d="M8 16H3v5" /></Svg>

/* 搜索 */
export const SearchIcon = (p: IconProps) => <Svg {...p}><circle cx="11" cy="11" r="8" /><path d="m21 21-4.3-4.3" /></Svg>

/* 上传 */
export const UploadIcon = (p: IconProps) => <Svg {...p}><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" /><polyline points="17 8 12 3 7 8" /><line x1="12" x2="12" y1="3" y2="15" /></Svg>

/* 复制 */

/* 链接（绑定） */
export const LinkIcon = (p: IconProps) => <Svg {...p}><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71" /><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71" /></Svg>

/* 笔记编辑器工具栏（T51，2026-12-08） */
export const BoldIcon = (p: IconProps) => <Svg {...p}><path d="M14 12a4 4 0 0 0 0-8H6v8" /><path d="M15 20a4 4 0 0 0 0-8H6v8Z" /></Svg>
export const ItalicIcon = (p: IconProps) => <Svg {...p}><line x1="19" y1="4" x2="10" y2="4" /><line x1="14" y1="20" x2="5" y2="20" /><line x1="15" y1="4" x2="9" y2="20" /></Svg>
export const HeadingIcon = (p: IconProps) => <Svg {...p}><path d="M6 12h12" /><path d="M6 20V4" /><path d="M18 20V4" /><path d="M20 20h-4" /><path d="M4 20h4" /></Svg>
export const ListIcon = (p: IconProps) => <Svg {...p}><line x1="8" y1="6" x2="21" y2="6" /><line x1="8" y1="12" x2="21" y2="12" /><line x1="8" y1="18" x2="21" y2="18" /><line x1="3" y1="6" x2="3.01" y2="6" /><line x1="3" y1="12" x2="3.01" y2="12" /><line x1="3" y1="18" x2="3.01" y2="18" /></Svg>
export const QuoteIcon = (p: IconProps) => <Svg {...p}><path d="M17 6H3" /><path d="M21 12H8" /><path d="M21 18H8" /><path d="M3 12v6" /></Svg>
export const CodeIcon = (p: IconProps) => <Svg {...p}><polyline points="16 18 22 12 16 6" /><polyline points="8 6 2 12 8 18" /></Svg>
export const ImageIcon = (p: IconProps) => <Svg {...p}><rect x="3" y="3" width="18" height="18" rx="2" ry="2" /><circle cx="9" cy="9" r="2" /><path d="m21 15-3.086-3.086a2 2 0 0 0-2.828 0L6 21" /></Svg>
export const WikiIcon = (p: IconProps) => <Svg {...p}><path d="M8 3H7a2 2 0 0 0-2 2v5a2 2 0 0 1-2 2 2 2 0 0 1 2 2v5c0 1.1.9 2 2 2h1" /><path d="M16 21h1a2 2 0 0 0 2-2v-5c0-1.1.9-2 2-2a2 2 0 0 1-2-2V5a2 2 0 0 0-2-2h-1" /></Svg>
export const EyeIcon = (p: IconProps) => <Svg {...p}><path d="M2 12s3-7 10-7 10 7 10 7-3 7-10 7-10-7-10-7Z" /><circle cx="12" cy="12" r="3" /></Svg>

/* 断开链接（解绑） */

/* 包裹（拖拽上传占位） */
export const PackageIcon = (p: IconProps) => <Svg {...p}><path d="m7.5 4.27 9 5.15" /><path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z" /><path d="m3.3 7 8.7 5 8.7-5" /><path d="M12 22V12" /></Svg>

/* 下/上箭头（折叠展开/更多） */
export const ChevronDownIcon = (p: IconProps) => <Svg {...p}><path d="m6 9 6 6 6-6" /></Svg>
export const ChevronUpIcon = (p: IconProps) => <Svg {...p}><path d="m18 15-6-6-6 6" /></Svg>
export const ArrowDownIcon = (p: IconProps) => <Svg {...p}><path d="M12 5v14" /><path d="m19 12-7 7-7-7" /></Svg>

/* 播放/停止（监控启停） */

/* 文件夹/文件 */
export const FolderIcon = (p: IconProps) => <Svg {...p}><path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z" /></Svg>
export const FileIcon = (p: IconProps) => <Svg {...p}><path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z" /><path d="M14 2v4a2 2 0 0 0 2 2h4" /></Svg>

/* 趋势（环比涨跌） */
export const TrendingUpIcon = (p: IconProps) => <Svg {...p}><polyline points="22 7 13.5 15.5 8.5 10.5 2 17" /><polyline points="16 7 22 7 22 13" /></Svg>
export const TrendingDownIcon = (p: IconProps) => <Svg {...p}><polyline points="22 17 13.5 8.5 8.5 13.5 2 7" /><polyline points="16 17 22 17 22 11" /></Svg>

/* 警告三角 */
export const AlertIcon = (p: IconProps) => <Svg {...p}><path d="m21.73 18-8-14a2 2 0 0 0-3.48 0l-8 14A2 2 0 0 0 4 21h16a2 2 0 0 0 1.73-3Z" /><line x1="12" x2="12" y1="9" y2="13" /><line x1="12" x2="12.01" y1="17" y2="17" /></Svg>

/* 实心圆点（监控中） */
export const CircleDotIcon = (p: IconProps) => <Svg {...p}><circle cx="12" cy="12" r="10" /><circle cx="12" cy="12" r="3" fill="currentColor" stroke="none" /></Svg>
export const CircleIcon = (p: IconProps) => <Svg {...p}><circle cx="12" cy="12" r="10" /></Svg>

/* 加载中（旋转，配合 animation: spin 使用） */
export const LoaderIcon = (p: IconProps) => <Svg {...p}><path d="M21 12a9 9 0 1 1-6.219-8.56" /></Svg>

/* 书籍（知识库） */
export const BookIcon = (p: IconProps) => <Svg {...p}><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" /><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" /></Svg>

/* 星球（知识星球） */
export const PlanetIcon = (p: IconProps) => <Svg {...p}><circle cx="12" cy="12" r="10" /><path d="M14.8 9A21.1 21.1 0 0 0 12 3 21.1 21.1 0 0 0 9.2 9" /><path d="M14.8 15A21.1 21.1 0 0 1 12 21 21.1 21.1 0 0 1 9.2 15" /><path d="M3 15h18" /><path d="M3 9h18" /></Svg>

/* 思维导图（分支树） */

/* 笔记（文档） */
export const NoteIcon = (p: IconProps) => <Svg {...p}><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" /><polyline points="14 2 14 8 20 8" /><line x1="8" x2="16" y1="13" y2="13" /><line x1="8" x2="16" y1="17" y2="17" /></Svg>

/* 铅笔（编辑） */
export const EditIcon = (p: IconProps) => <Svg {...p}><path d="M17 3a2.85 2.83 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5Z" /></Svg>

/* 银河（螺旋星系 — 知识星球一级） */
export const GalaxyIcon = (p: IconProps) => <Svg {...p}><path d="M12 12c-1.5-2.5-3.5-3.5-6-3.5 0 2.5 1 4.5 3 5.5-2 1-3 3-3 5.5 2.5 0 4.5-1 6-3.5 1.5 2.5 3.5 3.5 6 3.5 0-2.5-1-4.5-3-5.5 2-1 3-3 3-5.5-2.5 0-4.5 1-6 3.5z" /><circle cx="12" cy="12" r="1.6" fill="currentColor" stroke="none" /></Svg>

/* 恒星（四芒星 — 知识星球二级：导图） */
export const StarIcon = (p: IconProps) => <Svg {...p}><path d="M12 2l2.2 7.8L22 12l-7.8 2.2L12 22l-2.2-7.8L2 12l7.8-2.2z" /><circle cx="12" cy="12" r="1.4" fill="currentColor" stroke="none" /></Svg>

/* 行星（带光环 — 知识星球三级：笔记） */
export const RingPlanetIcon = (p: IconProps) => <Svg {...p}><circle cx="12" cy="12" r="5.2" /><ellipse cx="12" cy="12" rx="9.5" ry="3.2" transform="rotate(-18 12 12)" /></Svg>

/* 卫星（小月亮 — 知识星球三级：手改笔记/自由笔记） */
export const MoonIcon = (p: IconProps) => <Svg {...p}><path d="M12 3a6.4 6.4 0 0 0 9 9 9 9 0 1 1-9-9Z" /></Svg>

/* 魔棒（AI 生成） */
export const WandIcon = (p: IconProps) => <Svg {...p}><path d="m21.64 3.64-1.28-1.28a1.21 1.21 0 0 0-1.72 0L2.36 18.64a1.21 1.21 0 0 0 0 1.72l1.28 1.28a1.2 1.2 0 0 0 1.72 0L21.64 5.36a1.2 1.2 0 0 0 0-1.72Z" /><path d="m14 7 3 3" /><path d="M5 6v4" /><path d="M19 14v4" /><path d="M10 2v2" /><path d="M7 8H3" /><path d="M21 16h-4" /><path d="M11 3H9" /></Svg>

/* 播放（lucide play：三角形） */
export const PlayIcon = (p: IconProps) => <Svg {...p}><polygon points="6 3 20 12 6 21 6 3" /></Svg>

/* 暂停（lucide pause：双竖条） */
export const PauseIcon = (p: IconProps) => <Svg {...p}><rect x="14" y="4" width="4" height="16" rx="1" /><rect x="6" y="4" width="4" height="16" rx="1" /></Svg>

/* 烧瓶（生态模拟页图标，lucide flask-conical） */
export const FlaskIcon = (p: IconProps) => <Svg {...p}><path d="M10 2v7.5L4.5 18a2 2 0 0 0 1.8 3h11.4a2 2 0 0 0 1.8-3L14 9.5V2" /><path d="M8.5 2h7" /><path d="M7 16h10" /></Svg>

/* 叶子（生态模拟，lucide leaf） */
export const LeafIcon = (p: IconProps) => <Svg {...p}><path d="M11 20A7 7 0 0 1 9.8 6.1C15.5 5 17 4.48 19 2c1 2 2 4.18 2 8 0 5.5-4.78 10-10 10Z" /><path d="M2 21c0-3 1.85-5.36 5.08-6C9.5 14.52 12 13 13 12" /></Svg>

/* T48 账号切换（2026-12-08）：登出 / 添加账号（lucide log-out / user-plus） */
export const LogOutIcon = (p: IconProps) => <Svg {...p}><path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4" /><polyline points="16 17 21 12 16 7" /><line x1="21" x2="9" y1="12" y2="12" /></Svg>
export const UserPlusIcon = (p: IconProps) => <Svg {...p}><path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" /><circle cx="9" cy="7" r="4" /><line x1="19" x2="19" y1="8" y2="14" /><line x1="22" x2="16" y1="11" y2="11" /></Svg>
