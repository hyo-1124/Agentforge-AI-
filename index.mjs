import fs from 'node:fs'
import http from 'node:http'
import path from 'node:path'
import process from 'node:process'

import QRCode from 'qrcode'
import qrcodeTerminal from 'qrcode-terminal'
import { ScanStatus, WechatyBuilder } from 'wechaty'
import { PuppetWechat4u } from 'wechaty-puppet-wechat4u'

const dataDir = process.env.WECHAT_BRIDGE_DATA_DIR || path.join(process.cwd(), 'data')
const startedAt = new Date().toISOString()

const config = {
  baseUrl: (process.env.AGENTFORGE_BASE_URL || 'http://localhost/api/v1').replace(/\/$/, ''),
  token: process.env.CHANNEL_BRIDGE_TOKEN || '',
  accountId: process.env.WECHAT_ACCOUNT_ID || 'default',
  memoryFile: process.env.WECHAT_MEMORY_FILE || path.join(dataDir, 'wechat.memory.json'),
  replyGroups: /^(1|true|yes)$/i.test(process.env.WECHAT_REPLY_GROUPS || ''),
  groupRequireMention: !/^(0|false|no)$/i.test(process.env.WECHAT_GROUP_REQUIRE_MENTION || 'true'),
  timeoutMs: Number(process.env.WECHAT_AGENTFORGE_TIMEOUT_MS || 120000),
  controlHost: process.env.WECHAT_BRIDGE_CONTROL_HOST || '0.0.0.0',
  controlPort: Number(process.env.WECHAT_BRIDGE_CONTROL_PORT || 8787),
  controlToken: process.env.WECHAT_BRIDGE_CONTROL_TOKEN || process.env.CHANNEL_BRIDGE_TOKEN || '',
  dataDir,
}

const bridgeState = {
  state: 'starting',
  logged_in: false,
  scan_status: '',
  qr: null,
  user: null,
  error: null,
  restarting: false,
  account_id: config.accountId,
  started_at: startedAt,
  updated_at: startedAt,
}

let restartPromise = null

function setBridgeState(patch) {
  Object.assign(bridgeState, patch, { updated_at: new Date().toISOString() })
}

function errorPayload(error) {
  const data = error?.response?.data
  const details = data
    ? {
        status: error?.response?.status,
        BaseResponse: data?.BaseResponse,
        ErrMsg: data?.ErrMsg,
        Ret: data?.Ret,
        code: data?.code,
      }
    : null
  let message = error?.tips || error?.message || String(error)
  const ret = data?.BaseResponse?.Ret ?? data?.Ret
  if (ret === 1 || /1\s*==\s*0/.test(message) || /微信初始化失败/.test(message)) {
    message =
      '微信初始化失败（Ret=1），该账号可能没有网页版登录权限，请更换微信小号后重试。'
  }
  return {
    message,
    details,
    at: new Date().toISOString(),
  }
}

function ensureDir(filePath) {
  fs.mkdirSync(path.dirname(filePath), { recursive: true })
}

function ensureDataDir() {
  fs.mkdirSync(config.dataDir, { recursive: true })
}

function loadMemory() {
  try {
    if (fs.existsSync(config.memoryFile)) {
      return JSON.parse(fs.readFileSync(config.memoryFile, 'utf8'))
    }
  } catch (error) {
    console.warn('[wechat-bridge] failed to load memory file:', error.message)
  }
  return undefined
}

function saveMemory(payload) {
  try {
    ensureDir(config.memoryFile)
    fs.writeFileSync(config.memoryFile, JSON.stringify(payload), 'utf8')
  } catch (error) {
    console.warn('[wechat-bridge] failed to save memory file:', error.message)
  }
}

function scanStatusName(status) {
  if (typeof status === 'string') return status
  return ScanStatus[status] || String(status)
}

async function onScan(qrcode, status) {
  const name = scanStatusName(status)
  const url = `https://wechaty.js.org/qrcode/${encodeURIComponent(qrcode)}`
  const isWaiting = name === 'Waiting' || name === 'Timeout'
  if (isWaiting) {
    console.log(`[wechat-bridge] scan required (${name})`)
    qrcodeTerminal.generate(qrcode, { small: true })
    console.log(`[wechat-bridge] qr url: ${url}`)
    try {
      ensureDataDir()
      const qrPng = path.join(config.dataDir, 'qrcode.png')
      const dataUrl = await QRCode.toDataURL(qrcode, { width: 320, margin: 1 })
      await QRCode.toFile(qrPng, qrcode, { width: 320, margin: 1 })
      setBridgeState({
        state: name === 'Timeout' ? 'expired' : 'waiting',
        scan_status: name,
        logged_in: false,
        qr: { data_url: dataUrl, url, generated_at: new Date().toISOString() },
      })
      console.log(`[wechat-bridge] qr image saved: ${qrPng}`)
    } catch (error) {
      console.warn('[wechat-bridge] failed to save qr image:', error.message)
      setBridgeState({
        state: 'waiting',
        scan_status: name,
        logged_in: false,
        qr: { data_url: '', url, generated_at: new Date().toISOString() },
        error: errorPayload(error),
      })
    }
  } else {
    console.log(`[wechat-bridge] scan status: ${name}`)
    if (name === 'Scanned') {
      setBridgeState({ state: 'scanned', scan_status: name, qr: null })
    } else if (name === 'Confirmed') {
      setBridgeState({ state: 'starting', scan_status: name, qr: null })
    } else {
      setBridgeState({ scan_status: name })
    }
  }
}

function onLogin(user) {
  const name = user.name()
  console.log(`[wechat-bridge] logged in as ${name} (${user.id})`)
  setBridgeState({
    state: 'logged_in',
    logged_in: true,
    scan_status: '',
    qr: null,
    user: { id: user.id, name },
    error: null,
  })
}

function onLogout(user) {
  const name = user.name()
  console.log(`[wechat-bridge] logged out: ${name} (${user.id})`)
  setBridgeState({
    state: 'logged_out',
    logged_in: false,
    qr: null,
    user: { id: user.id, name },
  })
}

function onError(error) {
  console.error('[wechat-bridge] error:', error)
  const payload = errorPayload(error)
  if (payload.details) {
    console.error('[wechat-bridge] error response:', JSON.stringify(payload.details))
  }
  setBridgeState({
    state: bridgeState.logged_in ? bridgeState.state : 'error',
    error: payload,
  })
}

async function postToAgentForge(payload) {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), config.timeoutMs)
  try {
    const headers = { 'Content-Type': 'application/json' }
    if (config.token) headers['X-Channel-Token'] = config.token
    const response = await fetch(`${config.baseUrl}/channels/weixin/inbound`, {
      method: 'POST',
      headers,
      body: JSON.stringify(payload),
      signal: controller.signal,
    })
    const text = await response.text()
    let data
    try {
      data = JSON.parse(text)
    } catch {
      throw new Error(`invalid response ${response.status}: ${text.slice(0, 500)}`)
    }
    if (!response.ok || data.code !== 0) {
      throw new Error(data?.message || `request failed with status ${response.status}`)
    }
    return data.data || {}
  } finally {
    clearTimeout(timer)
  }
}

function normalizeText(text) {
  return String(text || '').replace(/\r\n/g, '\n').trim()
}

async function shouldHandleMessage(message, bot) {
  if (message.self()) return false
  const typeName = typeof message.type === 'function' ? message.type() : message.type
  const isText = typeName === bot.Message.Type.Text || typeName === 1 || typeName === 'Text'
  if (!isText) return false

  const room = message.room()
  if (!room) return true
  if (!config.replyGroups) return false
  if (!config.groupRequireMention) return true
  if (typeof message.mentionSelf === 'function') {
    return await message.mentionSelf()
  }
  return false
}

async function buildPayload(message, bot) {
  const room = message.room()
  const talker = message.talker()
  const text = normalizeText(message.text())
  let content = text

  if (room && config.groupRequireMention) {
    const selfName = bot.currentUser?.name?.() || ''
    if (selfName) {
      content = content.replace(new RegExp(`@${selfName}[\\s\\u2005]*`, 'g'), '').trim()
    }
    content = content.replace(/^@[^\s]+[\s\u2005]*/g, '').trim()
  }

  return {
    channel: 'weixin',
    account_id: config.accountId,
    external_user_id: talker?.id || 'unknown-user',
    external_message_id: message.id || `${Date.now()}`,
    external_conversation_id: room ? room.id : (talker?.id || 'unknown-user'),
    message_type: 'text',
    content,
    display_name: talker?.name?.() || talker?.id || '',
    is_group: Boolean(room),
    raw: {
      room_id: room?.id || null,
      room_topic: room ? await room.topic().catch(() => '') : null,
      talker_id: talker?.id || null,
      talker_name: talker?.name?.() || null,
    },
  }
}

async function handleMessage(message) {
  try {
    if (!(await shouldHandleMessage(message, bot))) return
    const payload = await buildPayload(message, bot)
    if (!payload.content) return

    const prefix = payload.is_group ? `[group ${payload.external_conversation_id}]` : '[dm]'
    console.log(`[wechat-bridge] <- ${prefix} ${payload.display_name || payload.external_user_id}: ${payload.content}`)

    const result = await postToAgentForge(payload)
    const reply = normalizeText(result.reply)
    if (!reply) return

    await message.say(reply)
    console.log(`[wechat-bridge] -> ${prefix} ${payload.external_user_id}: ${reply.slice(0, 120)}`)
  } catch (error) {
    console.error('[wechat-bridge] message handling failed:', error.message || error)
    try {
      await message.say('服务暂时不可用，请稍后再试。')
    } catch {
      // ignore reply failures
    }
  }
}

const puppet = new PuppetWechat4u({
  uos: true,
})

const bot = WechatyBuilder.build({
  name: 'agentforge-wechat-bridge',
  puppet,
})

bot.on('scan', onScan)
bot.on('login', onLogin)
bot.on('logout', onLogout)
bot.on('error', onError)
bot.on('message', handleMessage)

function sendJson(response, statusCode, payload) {
  const body = JSON.stringify(payload)
  response.writeHead(statusCode, {
    'Content-Type': 'application/json; charset=utf-8',
    'Content-Length': Buffer.byteLength(body),
    'Cache-Control': 'no-store',
  })
  response.end(body)
}

function controlAuthorized(request) {
  if (!config.controlToken) return true
  const header = request.headers['x-bridge-token']
  const auth = request.headers.authorization || ''
  const bearer = auth.toLowerCase().startsWith('bearer ') ? auth.slice(7).trim() : ''
  return header === config.controlToken || bearer === config.controlToken
}

async function restartBot() {
  if (restartPromise) return restartPromise
  restartPromise = (async () => {
    setBridgeState({
      state: 'restarting',
      restarting: true,
      logged_in: false,
      scan_status: '',
      qr: null,
      user: null,
      error: null,
    })
    try {
      try {
        await bot.stop()
      } catch (error) {
        console.warn('[wechat-bridge] stop before restart failed:', error.message)
      }
      await new Promise((resolve) => setTimeout(resolve, 1000))
      setBridgeState({ state: 'starting' })
      await bot.start()
    } catch (error) {
      console.error('[wechat-bridge] restart failed:', error)
      setBridgeState({ state: 'error', error: errorPayload(error) })
    } finally {
      setBridgeState({ restarting: false })
      restartPromise = null
    }
  })()
  return restartPromise
}

const controlServer = http.createServer(async (request, response) => {
  try {
    const url = new URL(request.url || '/', `http://${request.headers.host || 'localhost'}`)
    if (request.method === 'GET' && url.pathname === '/health') {
      sendJson(response, 200, { ok: true, state: bridgeState.state })
      return
    }
    if (!controlAuthorized(request)) {
      sendJson(response, 401, { ok: false, message: 'unauthorized' })
      return
    }
    if (request.method === 'GET' && url.pathname === '/status') {
      sendJson(response, 200, { ok: true, ...bridgeState })
      return
    }
    if (request.method === 'POST' && url.pathname === '/control/restart') {
      void restartBot()
      sendJson(response, 202, { ok: true, state: 'restarting' })
      return
    }
    sendJson(response, 404, { ok: false, message: 'not found' })
  } catch (error) {
    console.error('[wechat-bridge] control request failed:', error)
    sendJson(response, 500, { ok: false, message: error.message || 'internal error' })
  }
})

async function main() {
  await new Promise((resolve, reject) => {
    controlServer.once('error', reject)
    controlServer.listen(config.controlPort, config.controlHost, () => {
      controlServer.off('error', reject)
      resolve()
    })
  })
  console.log(`[wechat-bridge] control server: http://${config.controlHost}:${config.controlPort}`)
  if (!config.token) {
    console.warn('[wechat-bridge] CHANNEL_BRIDGE_TOKEN is empty. This only works when AgentForge APP_ENV=dev.')
  }
  console.log(`[wechat-bridge] AgentForge: ${config.baseUrl}`)
  console.log(`[wechat-bridge] account_id: ${config.accountId}`)
  console.log(`[wechat-bridge] groups: ${config.replyGroups ? 'enabled' : 'disabled'}`)

  const memory = loadMemory()
  if (memory && puppet.memory) {
    try {
      puppet.memory.payload = memory
      console.log('[wechat-bridge] loaded puppet memory snapshot')
    } catch (error) {
      console.warn('[wechat-bridge] failed to apply memory snapshot:', error.message)
    }
  }

  try {
    await bot.start()
    console.log('[wechat-bridge] bot started')
  } catch (error) {
    console.error('[wechat-bridge] bot start failed:', error)
    setBridgeState({ state: 'error', error: errorPayload(error) })
  }

  const persist = () => {
    try {
      if (puppet.memory?.payload) saveMemory(puppet.memory.payload)
    } catch (error) {
      console.warn('[wechat-bridge] memory persist failed:', error.message)
    }
  }
  const timer = setInterval(persist, 30000)
  timer.unref?.()

  const shutdown = async (signal) => {
    console.log(`[wechat-bridge] shutting down (${signal})`)
    clearInterval(timer)
    persist()
    try {
      await bot.stop()
    } finally {
      controlServer.close()
      process.exit(0)
    }
  }
  process.on('SIGINT', () => { void shutdown('SIGINT') })
  process.on('SIGTERM', () => { void shutdown('SIGTERM') })
}

process.on('uncaughtException', (error) => {
  console.error('[wechat-bridge] uncaughtException:', error)
  setBridgeState({
    state: bridgeState.logged_in ? bridgeState.state : 'error',
    error: errorPayload(error),
  })
})

process.on('unhandledRejection', (error) => {
  console.error('[wechat-bridge] unhandledRejection:', error)
  setBridgeState({
    state: bridgeState.logged_in ? bridgeState.state : 'error',
    error: errorPayload(error),
  })
})

main().catch((error) => {
  console.error('[wechat-bridge] fatal:', error)
  process.exit(1)
})
