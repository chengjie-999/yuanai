# -*- coding: utf-8 -*-
"""本地设置面板（2026-11-11 用户拍板：托盘原生弹窗老旧，网页化对齐网站风格）

托盘进程内置本地 HTTP 服务（127.0.0.1 随机端口，stdlib http.server 零新依赖），
提供网站风格的设置面板：状态 / Agent 开关 / Claude Code 工作目录 / 重新注册
（网页输码替代老旧 InputBox）/ 检查更新 / 退出。安全面：只绑 127.0.0.1——
本机任意进程本就同信任级（可读数据目录），无鉴权与本地服务惯例一致。

目录选择是唯一保留的原生件：浏览器拿不到目录绝对路径，网页按钮 → 托盘进程
跑 PowerShell FolderBrowserDialog（pick_directory）。
"""
import json
import logging
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from agent import cc_env

logger = logging.getLogger("agent.panel")

AGENT_VERSION = getattr(__import__("agent.tray", fromlist=["AGENT_VERSION"]), "AGENT_VERSION", "")

_PAGE_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>小元AI Agent 设置</title>
<style>
  :root {
    --bg-primary: #f8fafc; --bg-secondary: #f1f5f9; --bg-input: #ffffff;
    --bg-tertiary: #e2e8f0; --text-primary: #0f172a; --text-secondary: #475569;
    --text-muted: #64748b; --border: #cbd5e1; --border-light: #e2e8f0;
    --accent: #2563eb; --accent-light: rgba(37,99,235,.09);
    --accent-gradient: linear-gradient(135deg, #3b82f6, #2563eb, #1d4ed8);
    --danger: #dc2626; --success: #16a34a; --warning: #d97706;
    --shadow-sm: 0 1px 2px rgba(15,23,42,.05);
    --shadow-md: 0 4px 16px rgba(15,23,42,.10);
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --bg-primary: #0b1220; --bg-secondary: #101a2c; --bg-input: #1b2942;
      --bg-tertiary: #16233a; --text-primary: #e2e8f0; --text-secondary: #94a3b8;
      --text-muted: #64748b; --border: #2b3b56; --border-light: #1f2c44;
      --accent: #60a5fa; --accent-light: rgba(96,165,250,.13);
      --accent-gradient: linear-gradient(135deg, #60a5fa, #3b82f6, #2563eb);
      --danger: #f87171; --success: #4ade80; --warning: #fbbf24;
      --shadow-sm: 0 1px 2px rgba(0,0,0,.30);
      --shadow-md: 0 4px 16px rgba(0,0,0,.50);
    }
  }
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body {
    font-family: 'PingFang SC','Microsoft YaHei',sans-serif;
    background: var(--bg-primary); color: var(--text-primary);
    min-height: 100vh; padding: 24px 16px 48px;
  }
  .wrap { max-width: 640px; margin: 0 auto; display: flex; flex-direction: column; gap: 14px; }
  .head { display: flex; align-items: center; gap: 12px; margin-bottom: 4px; }
  .mascot { width: 44px; height: 44px; border-radius: 50%; background: var(--accent-gradient);
            box-shadow: 0 0 18px rgba(59,130,246,.35); flex-shrink: 0;
            display: flex; align-items: center; justify-content: center; }
  .mascot-core { width: 12px; height: 12px; border-radius: 50%; background: rgba(255,255,255,.9);
                 animation: breathe 3s ease-in-out infinite; }
  @keyframes breathe { 0%,100% { transform: scale(1); opacity:.85 } 50% { transform: scale(1.25); opacity:1 } }
  h1 { font-size: 20px; font-weight: 700; }
  .sub { font-size: 12px; color: var(--text-muted); margin-top: 2px; }
  .card { background: var(--bg-input); border: 1px solid var(--border-light);
          border-radius: 14px; padding: 16px 18px; box-shadow: var(--shadow-sm); }
  .card h2 { font-size: 14px; font-weight: 600; margin-bottom: 12px; }
  .row { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 8px 0; }
  .row + .row { border-top: 1px solid var(--border-light); }
  .row .label { font-size: 13px; }
  .row .hint { font-size: 11px; color: var(--text-muted); margin-top: 2px; }
  .row .value { font-size: 12px; color: var(--text-secondary); max-width: 60%; overflow: hidden;
                text-overflow: ellipsis; white-space: nowrap; text-align: right; }
  .dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin-right: 6px; vertical-align: 1px; }
  .dot.online { background: var(--success); } .dot.offline { background: var(--text-muted); }
  .dot.working { background: var(--warning); } .dot.err { background: var(--danger); }
  .logbox { font-family: Consolas,'Courier New',monospace; font-size: 11px; color: var(--text-secondary);
            background: var(--bg-secondary); border: 1px solid var(--border-light); border-radius: 8px;
            padding: 10px; margin-top: 8px; max-height: 220px; overflow-y: auto; white-space: pre-wrap;
            word-break: break-all; display: none; }
  /* 开关（网页化 toggle） */
  .switch { position: relative; width: 40px; height: 22px; flex-shrink: 0; cursor: pointer; }
  .switch input { opacity: 0; width: 0; height: 0; }
  .slider { position: absolute; inset: 0; background: var(--bg-tertiary); border-radius: 999px;
            transition: background .15s; }
  .slider:before { content: ''; position: absolute; width: 16px; height: 16px; left: 3px; top: 3px;
                   background: #fff; border-radius: 50%; transition: transform .15s;
                   box-shadow: 0 1px 3px rgba(0,0,0,.25); }
  .switch input:checked + .slider { background: var(--accent); }
  .switch input:checked + .slider:before { transform: translateX(18px); }
  .btn { border: none; border-radius: 6px; padding: 7px 14px; font-size: 13px; font-weight: 600;
         cursor: pointer; transition: opacity .15s; font-family: inherit; }
  .btn:disabled { opacity: .5; cursor: default; }
  .btn-primary { background: var(--accent-gradient); color: #fff; }
  .btn-outline { background: transparent; border: 1px solid var(--border); color: var(--text-primary); }
  .btn-danger { background: transparent; border: 1px solid var(--danger); color: var(--danger); }
  .input { width: 100%; border: 1px solid var(--border); border-radius: 6px; padding: 8px 10px;
           font-size: 13px; background: var(--bg-input); color: var(--text-primary);
           font-family: inherit; margin: 6px 0 10px; }
  .input:focus { outline: none; border-color: var(--accent); }
  .msg { font-size: 12px; margin-top: 8px; min-height: 16px; }
  .msg.ok { color: var(--success); } .msg.err { color: var(--danger); } .msg.info { color: var(--text-muted); }
  .foot { text-align: center; font-size: 11px; color: var(--text-muted); margin-top: 8px; }
  @media (prefers-reduced-motion: reduce) { .mascot-core { animation: none; } }
</style>
</head>
<body>
<div class="wrap">
  <div class="head">
    <div class="mascot"><div class="mascot-core"></div></div>
    <div>
      <h1>小元AI Agent 设置</h1>
      <div class="sub">本机智能体 · 设置只作用于这台电脑</div>
    </div>
  </div>

  <div class="card">
    <h2>状态</h2>
    <div class="row"><div class="label">运行状态<span id="st-dot" class="dot offline"></span><span id="st-text" style="font-size:12px;color:var(--text-secondary)">离线</span></div>
      <div class="value" id="st-version">版本 —</div></div>
    <div class="row"><div class="label">绑定账号</div><div class="value" id="st-account">—</div></div>
    <div class="row"><div class="label">Claude Code 工作目录
      <div class="hint">Claude 委派的代码仓库（越界写入会被拒绝）</div></div>
      <div class="value" id="st-ws">—</div></div>
  </div>

  <div class="card">
    <h2>能力开关</h2>
    <div id="toggles"></div>
  </div>

  <div class="card" id="card-ccenv">
    <h2>Claude Code 环境</h2>
    <div class="hint" style="font-size:12px;color:var(--text-muted);margin-bottom:6px">
      本机智能体的终端入口：自动装好 Claude Code + 小元AI 插件（Node.js / Git 缺了也会补上，约 2 分钟）。Key 只写进这台电脑，不上传</div>
    <div id="cc-checks"></div>
    <div style="margin-top:10px">
      <input class="input" id="in-cc-key" type="password" placeholder="粘贴 DeepSeek API Key（sk- 开头；还没有？platform.deepseek.com/api_keys 免费获取）" autocomplete="off">
      <div style="display:flex;gap:8px;margin-top:6px">
        <input class="input" id="in-cc-main" style="margin:0;flex:1" placeholder="主模型（默认 deepseek-v4-pro[1m]，可不填）" autocomplete="off">
        <input class="input" id="in-cc-haiku" style="margin:0;flex:1" placeholder="快模型（默认 deepseek-v4-flash，可不填）" autocomplete="off">
      </div>
    </div>
    <div style="display:flex;gap:8px;margin-top:10px;flex-wrap:wrap">
      <button class="btn btn-primary" id="btn-cc-deploy">一键补全</button>
      <button class="btn btn-outline" id="btn-cc-verify">验证 Key</button>
      <button class="btn btn-outline" id="btn-cc-open">打开终端</button>
      <button class="btn btn-danger" id="btn-cc-uninstall">还原环境</button>
    </div>
    <div style="margin-top:10px">
      <div class="label" style="margin-bottom:4px">打开终端默认方式（托盘「打开终端」用）</div>
      <div id="cc-pref" style="display:flex;gap:14px;flex-wrap:wrap;font-size:13px;color:var(--text-secondary)">
        <label style="display:inline-flex;align-items:center;gap:4px;cursor:pointer"><input type="radio" name="ccpref" value="auto" checked>智能（CC 优先）</label>
        <label style="display:inline-flex;align-items:center;gap:4px;cursor:pointer"><input type="radio" name="ccpref" value="cc">Claude Code</label>
        <label style="display:inline-flex;align-items:center;gap:4px;cursor:pointer"><input type="radio" name="ccpref" value="tui">内置终端</label>
      </div>
    </div>
    <div class="msg" id="m-cc"></div>
    <pre class="logbox" id="cc-log"></pre>
  </div>

  <div class="card">
    <h2>Claude Code 工作目录</h2>
    <button class="btn btn-outline" id="btn-pick">选择文件夹…</button>
    <div class="msg info" id="m-pick">浏览器无法获取目录绝对路径，选择时会弹出系统目录选择框（仅此一次系统件）。</div>
  </div>

  <div class="card">
    <h2>Obsidian 双向同步</h2>
    <div class="hint" style="font-size:12px;color:var(--text-muted);margin-bottom:6px">
      选择 Obsidian vault 里的「知识星球」目录（本地笔记 ↔ 网站知识星球自动同步）</div>
    <div class="row"><div class="label">当前目录</div><div class="value" id="st-vault">—</div></div>
    <button class="btn btn-outline" id="btn-pick-vault">选择文件夹…</button>
    <div class="msg" id="m-vault"></div>
  </div>

  <div class="card" id="card-pair">
    <h2>账号配对</h2>
    <div class="hint" style="font-size:12px;color:var(--text-muted);margin-bottom:6px">
      用已登录的手机或电脑打开 <b>cjyuanai.cn/device</b>，输入下面的 6 位配对码（15 分钟内有效）</div>
    <div id="pair-box" style="display:none">
      <div style="font-family:monospace;font-size:34px;font-weight:700;letter-spacing:10px;color:var(--accent);padding:10px 0;text-align:center" id="pair-code">——————</div>
      <div class="msg info" id="m-pair">等待你在网站输入配对码…</div>
      <button class="btn btn-outline" id="btn-pair-retry" style="display:none;margin-top:6px">重新生成配对码</button>
    </div>
    <div class="msg info" id="m-pair-empty" style="margin:0">当前无需配对（已绑定账号）。更换账号：在网站「本地 Agent」页解绑本设备后回到这里，或点右上角「重新配对」。</div>
  </div>

  <div class="card">
    <h2>更新</h2>
    <div class="row"><div class="label">当前版本</div><div class="value" id="up-ver">—</div></div>
    <div style="display:flex;gap:8px;margin-top:8px;flex-wrap:wrap">
      <button class="btn btn-outline" id="btn-check">检查更新</button>
      <button class="btn btn-primary" id="btn-update" disabled>立即更新</button>
    </div>
    <div class="msg" id="m-update"></div>
  </div>

  <div class="card">
    <h2>退出</h2>
    <button class="btn btn-danger" id="btn-quit">退出 Agent</button>
    <div class="hint" style="font-size:11px;color:var(--text-muted);margin-top:6px">
      退出后云端对话将回退为云端应答；再次双击桌面图标即可恢复</div>
  </div>

  <div class="foot">小元AI Agent · 设置面板运行在本机（127.0.0.1），不联网传输</div>
</div>
<script>
  const $ = (id) => document.getElementById(id)
  const setMsg = (id, text, kind) => { const el = $(id); el.textContent = text || ''; el.className = 'msg' + (kind ? ' ' + kind : '') }
  const post = async (path, body) => {
    const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : '{}' })
    return r.json().catch(() => ({ ok: false, error: '响应异常' }))
  }
  const AGENT_LABELS = { analysis: '数据分析', collection: '数据采集', automation: '自动化', claude: 'Claude Code' }

  async function refresh() {
    const st = await (await fetch('/api/status')).json()
    const dot = $('st-dot'); dot.className = 'dot ' + (st.status || 'offline')
    $('st-text').textContent = st.status === 'online' ? '在线' : st.status === 'working' ? '执行中' : '离线'
    $('st-version').textContent = '版本 ' + (st.version || '—')
    $('st-account').textContent = st.profile || '未绑定'
    $('st-ws').textContent = st.workspace || '—'
    $('st-vault').textContent = (st.vault && st.vault.path) || (st.vault && st.vault.enabled ? '已开启' : '未设置')
    $('up-ver').textContent = st.version || '—'
    const box = $('toggles'); box.innerHTML = ''
    for (const [key, label] of Object.entries(AGENT_LABELS)) {
      const row = document.createElement('div'); row.className = 'row'
      const lab = document.createElement('div'); lab.className = 'label'; lab.textContent = label
      const sw = document.createElement('label'); sw.className = 'switch'
      sw.innerHTML = `<input type="checkbox" ${st.toggles[key] ? 'checked' : ''}><span class="slider"></span>`
      sw.querySelector('input').onchange = async (e) => {
        const res = await post('/api/toggle', { key, enabled: e.target.checked })
        if (!res.ok) { setMsg('m-pick', res.error || '切换失败', 'err'); refresh() }
      }
      sw.title = '开启/关闭' + label
      row.appendChild(lab); row.appendChild(sw); box.appendChild(row)
    }
  }

  $('btn-pick').onclick = async () => {
    setMsg('m-pick', '正在打开目录选择框…', 'info')
    const res = await post('/api/pick-workspace')
    if (res.ok) { setMsg('m-pick', '已设为：' + res.path, 'ok'); refresh() }
    else setMsg('m-pick', res.error || '未选择', res.cancelled ? 'info' : 'err')
  }
  $('btn-pick-vault').onclick = async () => {
    setMsg('m-vault', '正在打开目录选择框…', 'info')
    const res = await post('/api/pick-vault')
    if (res.ok) { setMsg('m-vault', res.message || ('已设为：' + res.path), 'ok'); refresh() }
    else setMsg('m-vault', res.error || '未选择', res.cancelled ? 'info' : 'err')
  }
  // T61-C3（2026-12-10）：配对卡 2s 轮询 tray 配对状态（idle/pairing/bound）
  async function refreshPair() {
    const p = await (await fetch('/api/pair')).json().catch(() => ({}))
    const box = $('pair-box'), empty = $('m-pair-empty'), retry = $('btn-pair-retry')
    if (p.state === 'pairing') {
      box.style.display = 'block'; empty.style.display = 'none'
      $('pair-code').textContent = p.code || '——————'
      setMsg('m-pair', p.error || '等待你在网站输入配对码…', p.error ? 'err' : 'info')
      retry.style.display = 'none'
    } else if (p.state === 'bound') {
      box.style.display = 'block'; empty.style.display = 'none'
      $('pair-code').textContent = p.code || '已绑定'
      setMsg('m-pair', '配对成功，正在连接云端…', 'ok')
      retry.style.display = 'none'
    } else {
      box.style.display = 'none'; empty.style.display = 'block'
      if (p.error) {
        setMsg('m-pair-empty', p.error, 'err'); retry.style.display = 'block'
      } else {
        setMsg('m-pair-empty', '当前无需配对（已绑定账号）。更换账号：在网站「本地 Agent」页解绑本设备后回到这里。', 'info')
        retry.style.display = 'none'
      }
    }
  }
  $('btn-pair-retry').onclick = async () => {
    setMsg('m-pair-empty', '正在生成新配对码…', 'info')
    const res = await post('/api/pair-restart', {})
    if (!res.ok) setMsg('m-pair-empty', res.error || '重新配对失败', 'err')
  }
  $('btn-check').onclick = async () => {
    setMsg('m-update', '检查中…', 'info')
    const res = await post('/api/check-update')
    if (res.error) setMsg('m-update', res.error, 'err')
    else if (res.update_available) { setMsg('m-update', '发现新版本 v' + res.version + '，点「立即更新」自动升级', 'info'); $('btn-update').disabled = false }
    else setMsg('m-update', '已是最新版本', 'ok')
  }
  $('btn-update').onclick = async () => {
    if (!confirm('更新会下载新版并自动重启 Agent（约 200MB），确定继续？')) return
    $('btn-update').disabled = true
    setMsg('m-update', '正在下载更新（托盘图标会显示进度）…', 'info')
    await post('/api/do-update')
  }
  $('btn-quit').onclick = async () => {
    if (!confirm('确定退出小元AI Agent？云端对话将回退为云端应答。')) return
    await post('/api/quit')
    document.body.innerHTML = '<div class="wrap"><div class="card"><h2>已退出</h2>' +
      '<p style="font-size:13px;color:var(--text-secondary);margin-top:6px">小元AI Agent 已退出，可关闭本页面。' +
      '再次使用请双击桌面「小元AI Agent」图标。</p></div></div>'
  }

  // ---- Claude Code 环境（T35 P0 + P1 默认方式）----
  const CC_LABELS = { node: 'Node.js', npm: 'npm', git: 'Git', claude: 'Claude Code', mcp: '小元AI 插件', key: 'DeepSeek Key' }
  const ccPrefEls = document.querySelectorAll('#cc-pref input[name="ccpref"]')
  ccPrefEls.forEach(el => {
    el.onchange = async () => {
      const res = await post('/api/cc-env/pref', { pref: el.value })
      if (res.ok) setMsg('m-cc', el.value === 'auto' ? '已设为智能（CC 优先）——环境就绪自动开 Claude Code，无 Key 用内置终端'
        : (el.value === 'cc' ? '已设为 Claude Code' : '已设为内置终端'), 'ok')
      else { setMsg('m-cc', res.error || '保存失败', 'err'); ccRefresh() }
    }
  })
  async function ccRefresh() {
    let r
    try { r = await (await fetch('/api/cc-env')).json() } catch (e) { return }
    const pref = r.pref || 'auto'
    ccPrefEls.forEach(el => { el.checked = el.value === pref })
    const box = $('cc-checks'); box.innerHTML = ''
    for (const [k, label] of Object.entries(CC_LABELS)) {
      const it = r.checks[k] || {}
      const row = document.createElement('div'); row.className = 'row'
      const lab = document.createElement('div'); lab.className = 'label'
      const dot = document.createElement('span')
      dot.className = 'dot ' + (it.ok ? 'online' : (it.pending ? 'working' : 'err'))
      lab.appendChild(dot); lab.appendChild(document.createTextNode(label))
      const val = document.createElement('div'); val.className = 'value'
      val.textContent = it.text || ''
      row.appendChild(lab); row.appendChild(val); box.appendChild(row)
    }
    if (r.state && r.state.log && r.state.log.length) {
      const lg = $('cc-log'); lg.style.display = 'block'
      lg.textContent = r.state.log.join('\n'); lg.scrollTop = lg.scrollHeight
    }
    if (r.state && r.state.running) {
      setMsg('m-cc', (r.state.action === 'uninstall' ? '正在还原…' : '正在补全（安装类步骤约 1-3 分钟）…'), 'info')
      setTimeout(ccRefresh, 2000)
    } else if (r.state && r.state.result) {
      setMsg('m-cc', r.state.result, r.state.ok === false ? 'err' : 'ok')
    }
  }
  $('btn-cc-deploy').onclick = async () => {
    const key = $('in-cc-key').value.trim()
    if (key && !key.startsWith('sk-')) { setMsg('m-cc', 'Key 需以 sk- 开头（去 platform.deepseek.com/api_keys 复制完整）', 'err'); return }
    setMsg('m-cc', '正在扫描环境…', 'info')
    const res = await post('/api/cc-env/deploy', {
      key,
      main_model: $('in-cc-main').value.trim(),
      haiku_model: $('in-cc-haiku').value.trim(),
    })
    if (!res.ok) { setMsg('m-cc', res.error || '启动失败', 'err'); return }
    setTimeout(ccRefresh, 500)
  }
  $('btn-cc-verify').onclick = async () => {
    const key = $('in-cc-key').value.trim()
    if (!key) { setMsg('m-cc', '请先粘贴 Key', 'err'); return }
    if (!key.startsWith('sk-')) { setMsg('m-cc', 'Key 需以 sk- 开头', 'err'); return }
    setMsg('m-cc', '验证中（直接问 DeepSeek 官方接口，Key 不出本机）…', 'info')
    const res = await post('/api/cc-env/verify-key', { key })
    if (!res.ok) setMsg('m-cc', res.error || '验证失败', 'err')
    else if (res.valid && !res.configured) setMsg('m-cc', 'Key 有效——点「一键补全」写入本机（已装好的步骤会自动跳过）', 'ok')
    else if (res.valid) setMsg('m-cc', 'Key 有效（本机已有配置；换成这个 Key 就点「一键补全」）', 'ok')
    else setMsg('m-cc', 'Key 无效：' + (res.error || '未知原因'), 'err')
  }
  $('btn-cc-open').onclick = async () => {
    const res = await post('/api/cc-env/open-terminal')
    if (!res.ok) setMsg('m-cc', res.error || '打不开', 'err')
  }
  $('btn-cc-uninstall').onclick = async () => {
    if (!confirm('还原环境会卸载 Claude Code、移除小元AI 插件并清除本机 Key 环境变量（Node.js / Git 不动）。确定？')) return
    const res = await post('/api/cc-env/uninstall')
    if (!res.ok) { setMsg('m-cc', res.error || '启动失败', 'err'); return }
    setTimeout(ccRefresh, 500)
  }

  refresh()
  ccRefresh()
  refreshPair()
  setInterval(refreshPair, 2000)
  if (location.search.includes('pair')) $('card-pair').scrollIntoView({ behavior: 'smooth' })
  if (location.search.includes('ccenv')) $('card-ccenv').scrollIntoView({ behavior: 'smooth' })
</script>
</body>
</html>
"""


class _Handler(BaseHTTPRequestHandler):
    tray = None  # 由服务器构造时注入（AgentTray 实例）

    def log_message(self, *a):
        pass  # 本地面板请求不打日志

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _html(self):
        body = _PAGE_HTML.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0:
                return {}
            raw = self.rfile.read(n)
            if n > 8192:
                return {}
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def do_GET(self):
        if self.path in ("/", "/panel"):
            self._html()
            return
        if self.path == "/api/status":
            self._json(self._tray_panel_status())
            return
        if self.path == "/api/cc-env":
            self._json(self._cc_env_status())
            return
        if self.path == "/api/pair":
            self._json(self._tray_pair_state())
            return
        self._json({"ok": False, "error": "not found"}, 404)

    def do_POST(self):
        body = self._read_body()
        if self.path == "/api/toggle":
            self._json(self._tray_toggle(body))
        elif self.path == "/api/pick-workspace":
            self._json(self._tray_pick_workspace())
        elif self.path == "/api/pick-vault":
            self._json(self._tray_pick_vault())
        elif self.path == "/api/pair-restart":
            self._json(self._tray_pair_restart(body))
        elif self.path == "/api/check-update":
            self._json(self._tray_check_update())
        elif self.path == "/api/do-update":
            self._json(self._tray_do_update())
        elif self.path == "/api/quit":
            self._json({"ok": True})
            threading.Thread(target=self._tray_quit, daemon=True).start()
        elif self.path == "/api/cc-env/deploy":
            self._json(self._cc_deploy(body))
        elif self.path == "/api/cc-env/verify-key":
            self._json(self._cc_verify_key(body))
        elif self.path == "/api/cc-env/open-terminal":
            self._json(self._cc_open_terminal())
        elif self.path == "/api/cc-env/uninstall":
            self._json(self._cc_uninstall())
        elif self.path == "/api/cc-env/pref":
            self._json(self._cc_env_pref(body))
        else:
            self._json({"ok": False, "error": "not found"}, 404)

    # ---- 转交托盘实例（面板 API 与菜单同一套逻辑） ----

    def _tray_panel_status(self):
        t = self.tray
        if not t:
            return {"ok": False, "error": "tray 未就绪"}
        try:
            from agent.cc_workspace import resolve_project_dir
            workspace = resolve_project_dir()
        except Exception:
            workspace = ""
        try:
            from agent.tray import _config_file
            from agent.vault_sync import load_vault_config
            vault_cfg = load_vault_config(str(_config_file()))
        except Exception:
            vault_cfg = {}
        return {
            "ok": True,
            "status": getattr(t, "_status", "offline"),
            "version": AGENT_VERSION or "—",
            "profile": getattr(t, "_profile_label", None) or "",
            "toggles": {k: bool(t.toggles.get(k, True)) for k in
                        ("analysis", "collection", "automation", "claude")},
            "workspace": workspace,
            # P3 vault 回归（2026-11-21）：网页面板 vault 状态（Obsidian 双向同步）
            "vault": {"enabled": bool(vault_cfg.get("enabled")),
                      "path": str(vault_cfg.get("path") or "")},
        }

    def _tray_pick_vault(self):
        """P3 vault 回归（2026-11-21）：网页按钮 → 托盘跑原生目录选择器
        （托盘菜单回调线程 tkinter 无焦点坑的根治——网页面板入口）→ 写配置
        → 重启同步循环；取消/托盘未就绪人话返回。"""
        t = self.tray
        if not t:
            return {"ok": False, "error": "托盘未就绪"}
        try:
            from agent import cc_workspace
            picked = cc_workspace.pick_directory("选择 Obsidian vault 的「知识星球」同步目录")
        except Exception as e:
            return {"ok": False, "error": f"目录选择失败：{str(e)[:100]}"}
        if not picked:
            return {"ok": False, "cancelled": True, "error": "未选择目录"}
        try:
            from agent.tray import _config_file
            from agent.vault_sync import save_vault_config
            save_vault_config(str(_config_file()),
                              {"enabled": True, "path": str(picked)})
        except Exception as e:
            return {"ok": False, "error": f"保存配置失败：{str(e)[:100]}"}
        msg = t.restart_vault_loop()
        return {"ok": True, "path": picked, "message": msg}

    def _tray_toggle(self, body):
        t = self.tray
        key = str(body.get("key", "") or "")
        if key not in ("analysis", "collection", "automation", "claude"):
            return {"ok": False, "error": "未知能力"}
        from agent.tray import save_toggles
        t.toggles[key] = bool(body.get("enabled"))
        save_toggles(t.toggles)
        t._trigger_restart()
        return {"ok": True}

    def _tray_pick_workspace(self):
        from agent import cc_workspace
        picked = cc_workspace.pick_directory("选择 Claude Code 的工作目录（代码仓库）")
        if not picked:
            return {"ok": False, "cancelled": True, "error": "未选择目录"}
        try:
            cc_workspace.set_project_dir(picked)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        return {"ok": True, "path": picked}

    def _tray_pair_state(self):
        """T61-C3（2026-12-10）：配对卡数据源——tray 的 _pair_state 直出"""
        t = self.tray
        if not t:
            return {"state": "idle", "code": "", "error": ""}
        return dict(getattr(t, "_pair_state", {}) or {})

    def _tray_pair_restart(self, body):
        """重新配对（新 6 位码）：面板按钮 → tray 配对循环（线程安全触发）"""
        t = self.tray
        if not t:
            return {"ok": False, "error": "tray 未就绪"}
        try:
            t._start_pairing()
        except Exception as e:
            return {"ok": False, "error": str(e)[:120]}
        return {"ok": True}

    def _tray_check_update(self):
        t = self.tray
        try:
            t._check_update_once()
        except Exception as e:
            return {"error": f"检查失败：{str(e)[:120]}"}
        if t._update_available:
            return {"update_available": True, "version": t._update_available,
                    "forced": t._update_forced}
        return {"update_available": False, "version": AGENT_VERSION or "—"}

    def _tray_do_update(self):
        t = self.tray
        if not t._update_available:
            return {"ok": False, "error": "当前没有可用的新版本（先点「检查更新」）"}
        threading.Thread(target=t._do_update, daemon=True).start()
        return {"ok": True}

    def _tray_quit(self):
        try:
            from agent.bridge_policy import kill_spawned_tree
            kill_spawned_tree()
        except Exception:
            pass
        t = self.tray
        if t:
            t._running = False
            try:
                t._icon.stop()
            except Exception:
                pass

    # ---- Claude Code 环境（T35 P0，2026-12-03） ----

    def _cc_env_status(self):
        st = getattr(_Handler, "ccstate", None)
        state = st.snapshot() if st else {
            "running": False, "action": "", "log": [], "result": "", "ok": True}
        # 扫描 5s TTL 缓存：面板 2s 轮询期间避免连跑 6 个子进程（claude mcp
        # list 最坏 60s 会卡页面）；任务结束后的下一次轮询自然拿到新结果
        now = time.time()
        if now - _CC_SCAN_CACHE["ts"] >= _CC_SCAN_TTL:
            try:
                _CC_SCAN_CACHE["data"] = cc_env.scan()
                _CC_SCAN_CACHE["ts"] = now
            except Exception as e:
                logger.warning("CC 环境扫描失败: %s", e)
        try:
            from agent.tray import load_terminal_pref
            pref = load_terminal_pref() or "auto"
        except Exception:
            pref = "auto"
        return {"ok": True, "checks": _CC_SCAN_CACHE["data"], "state": state,
                "pref": pref}

    def _cc_env_pref(self, body):
        """「打开终端」默认方式（T35 P1）：auto=智能（CC 优先）/ cc / tui"""
        pref = str(body.get("pref") or "").strip()
        if pref not in ("auto", "cc", "tui"):
            return {"ok": False, "error": "默认方式取值不对（智能 / Claude Code / 内置终端）"}
        try:
            from agent.tray import save_terminal_pref
            save_terminal_pref("" if pref == "auto" else pref)
        except Exception as e:
            return {"ok": False, "error": "保存失败：" + str(e)[:120]}
        return {"ok": True, "pref": pref}

    def _cc_deploy(self, body):
        key = str(body.get("key") or "").strip()
        main = str(body.get("main_model") or "").strip() or None
        haiku = str(body.get("haiku_model") or "").strip() or None
        if key and not key.startswith("sk-"):
            return {"ok": False, "error": "Key 需以 sk- 开头（去 platform.deepseek.com/api_keys 复制完整）"}
        for m in (main, haiku):
            if m and not cc_env.MODEL_RE.match(m):
                return {"ok": False, "error": "模型名格式不对（字母数字与 . _ : - [ ]）"}
        st = getattr(_Handler, "ccstate", None)
        if not st or not st.start("deploy"):
            return {"ok": False, "error": "已有任务在跑，等它完成"}
        threading.Thread(target=self._run_cc_deploy,
                         args=(key, main, haiku), daemon=True).start()
        return {"ok": True}

    def _run_cc_deploy(self, key, main, haiku):
        st = _Handler.ccstate

        def step(_step, _status, msg):
            st.append(msg)

        try:
            ready, summary = cc_env.deploy(key=key, main=main, haiku=haiku,
                                           on_step=step)
            st.finish(ready, summary)
        except Exception as e:
            logger.warning("CC 环境补全异常: %s", e)
            st.append("出错了：" + str(e)[:120])
            st.finish(False, "补全过程中出了错，详情见下方日志（重跑一次是安全的）")

    def _cc_verify_key(self, body):
        key = str(body.get("key") or "").strip()
        if not key:
            return {"ok": False, "error": "请先粘贴 Key"}
        if not key.startswith("sk-"):
            return {"ok": False, "error": "Key 需以 sk- 开头"}
        try:
            valid, err = cc_env.verify_key(key)
        except Exception as e:
            return {"ok": False, "error": "验证出错：" + str(e)[:120]}
        return {"ok": True, "valid": valid, "error": cc_env.mask_text(err),
                "configured": bool(os.environ.get("ANTHROPIC_AUTH_TOKEN"))}

    def _cc_open_terminal(self):
        ok, _txt = cc_env.check_claude()
        if not ok:
            return {"ok": False, "error": "Claude Code 还没装好——先点「一键补全」"}
        try:
            cc_env.launch_claude()
        except Exception as e:
            return {"ok": False, "error": str(e)[:120]}
        return {"ok": True}

    def _cc_uninstall(self):
        st = getattr(_Handler, "ccstate", None)
        if not st or not st.start("uninstall"):
            return {"ok": False, "error": "已有任务在跑，等它完成"}
        threading.Thread(target=self._run_cc_uninstall, daemon=True).start()
        return {"ok": True}

    def _run_cc_uninstall(self):
        st = _Handler.ccstate

        def step(_step, _status, msg):
            st.append(msg)

        try:
            _ready, summary = cc_env.uninstall_all(on_step=step)
            st.finish(True, summary)
        except Exception as e:
            logger.warning("CC 环境还原异常: %s", e)
            st.append("出错了：" + str(e)[:120])
            st.finish(False, "还原过程中出了错，详情见下方日志")


_CC_SCAN_TTL = 5.0
_CC_SCAN_CACHE = {"ts": 0.0, "data": {}}


class _CCState:
    """补全/还原任务状态（面板 2s 轮询展示进度；日志脱敏 + 截断纪律 #3：
    每行 160 字、最多 40 行，工具输出最坏情况有界）"""

    _MAX_LOG = 40
    _MAX_LINE = 160

    def __init__(self):
        self._lock = threading.Lock()
        self.running = False
        self.action = ""
        self.log = []
        self.result = ""
        self.ok = True

    def start(self, action):
        with self._lock:
            if self.running:
                return False
            self.running = True
            self.action = action
            self.log = []
            self.result = ""
            self.ok = True
            return True

    def append(self, text):
        text = cc_env.mask_text(str(text))[:_CCState._MAX_LINE]
        with self._lock:
            self.log.append(text)
            if len(self.log) > _CCState._MAX_LOG:
                del self.log[:-_CCState._MAX_LOG]

    def finish(self, ok, result):
        with self._lock:
            self.running = False
            self.ok = ok
            self.result = cc_env.mask_text(str(result))[:200]

    def snapshot(self):
        with self._lock:
            return {"running": self.running, "action": self.action,
                    "log": list(self.log), "result": self.result, "ok": self.ok}


class PanelServer:
    """本地设置面板服务：AgentTray 内嵌，127.0.0.1 随机端口"""

    def __init__(self, tray):
        self._tray = tray
        self._server = None
        self._port = 0

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._port}/panel"

    def start(self):
        try:
            _Handler.tray = self._tray
            _Handler.ccstate = _CCState()
            self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
            self._port = self._server.server_address[1]
            threading.Thread(target=self._server.serve_forever,
                             name="agent-panel", daemon=True).start()
            logger.info("设置面板已启动: %s", self.url)
            _write_panel_url(self.url)  # 终端 /panel 命令读此文件开面板（v3.1）
        except Exception as e:
            logger.warning("设置面板启动失败: %s", e)

    def stop(self):
        if self._server:
            try:
                self._server.shutdown()
                self._server.server_close()
            except Exception:
                pass
            self._server = None
        _clear_panel_url()


def _panel_url_path() -> str:
    try:
        from utils.data_path import root_path
        return os.path.join(root_path(), "data", "panel_url.json")
    except Exception:
        return ""


def _write_panel_url(url: str) -> None:
    """面板 URL 落盘（终端 /panel 命令入口用，2026-11-12）；失败静默"""
    try:
        p = _panel_url_path()
        if not p:
            return
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump({"url": url}, f)
    except Exception:
        pass


def _clear_panel_url() -> None:
    try:
        p = _panel_url_path()
        if p and os.path.exists(p):
            os.remove(p)
    except Exception:
        pass
