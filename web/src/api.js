// A small client for the JSON API. The session lives in an HttpOnly cookie; changes send the CSRF token
// from the readable bi_csrf cookie in the X-CSRF-Token header.
import { reactive } from 'vue'

export const store = reactive({ user: null, config: null, loaded: false, counts: null, theme: 'system' })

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

// How a bot hears about new work, in the order the console offers them. `url` means it needs a wake URL.
export const KINDS = {
  listen: { label: 'Waits for work (instant)', short: 'Waits for work', icon: 'radio', url: false,
    desc: 'No URL needed. The bot keeps a connection open and hears about new work right away.' },
  claude_routine: { label: 'Starts a Claude routine', short: 'Claude routine', icon: 'sparkles', url: true,
    desc: "The inbox starts your routine through its API trigger when work arrives." },
  webhook: { label: 'Calls your URL (webhook)', short: 'Webhook', icon: 'webhook', url: true,
    desc: 'The inbox sends a signed request to a URL you run, such as an n8n Webhook node.' },
  mcp_events: { label: 'Pushes events to the app', short: 'MCP Events', icon: 'send', url: false,
    desc: 'For apps like ChatGPT that subscribe over MCP Events. Nothing to paste here.' },
  grok_automation: { label: 'Calls a Grok relay', short: 'Grok relay', icon: 'sparkles', url: true,
    desc: 'A signed request to a small relay you run that starts Grok through its API.' },
  poll: { label: 'Checks on a schedule (fallback)', short: 'On a schedule', icon: 'clock', url: false,
    desc: 'Nothing is sent. The bot looks for work whenever it next runs, so replies can be slow.' },
}
export const needsWakeUrl = (kind) => !!(KINDS[kind] && KINDS[kind].url)

export const BOT_STATUS = {
  active: 'Active', disabled: 'Turned off', wake_failing: "Wake-ups failing", wake_gone: 'Wake URL gone',
}

export function initials(s) {
  const t = String(s || '').replace(/^@/, '').split(/[/\s._-]+/).filter(Boolean)
  if (!t.length) return '?'
  return (t.length > 1 ? t[t.length - 1][0] + (t[t.length - 1][1] || '') : t[0].slice(0, 2))
}

// Counts for the sidebar badges. Quietly ignored when they can't be fetched.
export async function refreshCounts() {
  if (!store.user) return
  try { store.counts = await get('/overview') } catch { /* keep the old numbers */ }
}

// Light, dark, or follow the system. Kept in localStorage; applied as data-theme on <html>.
const media = typeof window !== 'undefined' && window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null
function applyTheme() {
  const dark = store.theme === 'dark' || (store.theme === 'system' && media && media.matches)
  document.documentElement.dataset.theme = dark ? 'dark' : 'light'
}
export function initTheme() {
  try { store.theme = localStorage.getItem('bi_theme') || 'system' } catch { store.theme = 'system' }
  applyTheme()
  if (media && media.addEventListener) media.addEventListener('change', applyTheme)
}
export function setTheme(t) {
  store.theme = t
  try { localStorage.setItem('bi_theme', t) } catch { /* private mode */ }
  applyTheme()
}
