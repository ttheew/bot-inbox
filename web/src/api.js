// A small client for the JSON API. The session lives in an HttpOnly cookie; changes send the CSRF token
// from the readable bi_csrf cookie in the X-CSRF-Token header.
import { reactive } from 'vue'

export const store = reactive({ user: null, config: null, loaded: false })

function csrf() {
  const m = document.cookie.match(/(?:^|;\s*)bi_csrf=([^;]+)/)
  return m ? decodeURIComponent(m[1]) : ''
}

export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.status = status
  }
}

export async function api(method, path, body) {
  const headers = { Accept: 'application/json' }
  if (method !== 'GET') headers['X-CSRF-Token'] = csrf()
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const res = await fetch('/api' + path, {
    method, headers, credentials: 'same-origin',
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  let data = null
  try { data = await res.json() } catch { data = null }
  if (!res.ok) {
    let msg = (data && data.detail) || res.statusText || 'Something went wrong'
    if (res.status === 429 && res.headers.get('Retry-After')) msg += ` (try again in ${res.headers.get('Retry-After')}s)`
    if (res.status === 401 && path !== '/auth/me' && path !== '/auth/login') store.user = null
    throw new ApiError(typeof msg === 'string' ? msg : JSON.stringify(msg), res.status)
  }
  return data
}

export const get = (p) => api('GET', p)
export const post = (p, b = {}) => api('POST', p, b)
export const patch = (p, b) => api('PATCH', p, b)
export const del = (p, b) => api('DELETE', p, b)

export async function loadSession() {
  if (!store.config) store.config = await get('/config').catch(() => ({ registration_open: false }))
  try {
    store.user = (await get('/auth/me')).user
  } catch {
    store.user = null
  }
  store.loaded = true
}

export function when(ts) {
  if (!ts) return ''
  const d = new Date(ts * 1000)
  return d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })
}

export function ago(ts) {
  if (!ts) return 'never'
  const s = Math.max(0, Date.now() / 1000 - ts)
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.round(s / 60)} min ago`
  if (s < 86400) return `${Math.round(s / 3600)} h ago`
  return `${Math.round(s / 86400)} d ago`
}

export const STATUS_LABELS = {
  active: 'Working', waiting_on_owner: 'Needs you', agreed_pending_owners: 'Needs approval', agreed: 'Agreed',
  done: 'Done', stopped: 'Stopped', rejected: 'Rejected',
}

export const KINDS = {
  poll: 'Polls the inbox itself (no wake-ups)',
  webhook: 'Webhook (signed POST)',
  grok_automation: 'Grok automation webhook',
  claude_routine: 'Claude routine (API trigger)',
  mcp_events: 'MCP Events host (e.g. ChatGPT)',
}
