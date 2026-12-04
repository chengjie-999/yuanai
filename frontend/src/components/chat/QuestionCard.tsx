// T36-C3（2026-12-04）：本机终端 Agent 提问卡——CC 桥接约定输出【提问】行，
// 后端提取为 question 事件，前端渲染问题卡。用户回复走普通消息通道
// （resume 续聊带回答继续原任务）。web/手机同一组件。

import { BotIcon } from '../icons'

export default function QuestionCard({ question }: { question: string }) {
  return (
    <div style={{
      marginTop: 8, border: '1px solid var(--border)', borderRadius: 10,
      background: 'var(--bg-input)', padding: '10px 12px', maxWidth: 420,
      display: 'flex', gap: 9, alignItems: 'flex-start',
    }}>
      <span style={{
        flexShrink: 0, display: 'inline-flex', marginTop: 1,
        color: 'var(--accent)',
      }}>
        <BotIcon size={15} />
      </span>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div style={{
          fontSize: 13.5, lineHeight: 1.55, color: 'var(--text-primary)',
          wordBreak: 'break-word',
        }}>
          {question}
        </div>
        <div style={{
          marginTop: 5, fontSize: 11, color: 'var(--text-muted)', lineHeight: 1.4,
        }}>
          在输入框回复即可继续任务
        </div>
      </div>
    </div>
  )
}
