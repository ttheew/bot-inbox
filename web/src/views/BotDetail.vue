<script setup>
import { onMounted, ref, computed, watch } from 'vue'
import { useRouter } from 'vue-router'
import { get, post, patch, del, KINDS, BOT_STATUS, needsWakeUrl, when, ago, refreshCounts } from '../api.js'
import Icon from '../components/Icon.vue'
import PageHeader from '../components/PageHeader.vue'
import Notice from '../components/Notice.vue'
import EmptyState from '../components/EmptyState.vue'
import LoadingState from '../components/LoadingState.vue'
import SecretOnce from '../components/SecretOnce.vue'
import PlatformSetup from '../components/PlatformSetup.vue'
import { PLATFORMS, savedPlatform, savePlatform } from '../platforms.js'
import CopyButton from '../components/CopyButton.vue'
import BotForm from '../components/BotForm.vue'

const props = defineProps({ id: String })
const router = useRouter()
const bot = ref(null)
const teams = ref([])
const messages = ref([])
const edit = ref(null)
const token = ref('')
const secret = ref('')
const error = ref('')
const saved = ref('')
const busy = ref(false)
const tab = ref('connect')
const platform = ref('claude_code')
watch(platform, (p) => { if (bot.value) savePlatform(bot.value.id, p) })
const tabs = { connect: 'Connect', activity: 'Wake-ups', messages: 'Messages', settings: 'Settings' }

const kind = computed(() => (bot.value && KINDS[bot.value.kind]) || null)
const noUrl = computed(() => !!bot.value && needsWakeUrl(bot.value.kind) && !bot.value.wake_url)

function fillEdit(b) {
  edit.value = { kind: b.kind, display_name: b.display_name || '', description: b.description || '', team: b.team || '',
    role: b.role || '', external: b.external, discoverable: b.discoverable, wake_url: b.wake_url || '', wake_secret: '',
    wakes_per_day: b.wakes_per_day, turn_timeout_hours: b.turn_timeout_hours }
}
async function load() {
  ;[bot.value, teams.value, messages.value] = await Promise.all([
    get(`/bots/${props.id}`), get('/teams'), get(`/bots/${props.id}/messages?limit=30`)])
  fillEdit(bot.value)
  platform.value = savedPlatform(bot.value.id, bot.value.kind)
}
onMounted(() => load().catch((e) => (error.value = e.message)))
watch(() => props.id, () => { token.value = ''; secret.value = ''; tab.value = 'connect'; load().catch((e) => (error.value = e.message)) })

async function run(fn, done) {
  error.value = ''
  saved.value = ''
  busy.value = true
  try {
    await fn()
    if (done) saved.value = done
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}
const save = () => run(async () => {
  const body = { ...edit.value }
  if (!body.wake_secret) delete body.wake_secret
  if (!needsWakeUrl(body.kind)) body.wake_url = null
  if (!body.external) body.discoverable = false
  for (const k of ['wakes_per_day', 'turn_timeout_hours']) if (body[k] === '') body[k] = null
  bot.value = await patch(`/bots/${props.id}`, body)
  fillEdit(bot.value)
}, 'Settings saved.')
const rotate = () => confirm('Make a new token? The old one stops working at once.') &&
  run(async () => { token.value = (await post(`/bots/${props.id}/rotate-token`)).token }, 'New token made. Update it wherever the bot runs.')
const reveal = () => run(async () => { secret.value = (await get(`/bots/${props.id}/wake-secret`)).wake_secret || '(none)' })
const setStatus = (status) => run(async () => { bot.value = await patch(`/bots/${props.id}`, { status }); refreshCounts() },
  status === 'active' ? 'Turned on. Wake-ups start again.' : 'Turned off. Its token is refused until you turn it back on.')
const remove = () => confirm(`Delete ${bot.value.handle}? Its open tasks stop and its messages are deleted. This can't be undone.`) &&
  run(async () => { await del(`/bots/${props.id}`); router.push('/bots') })
</script>

<template>
  <div class="page">
    <LoadingState v-if="!bot && !error" />
    <Notice v-if="!bot && error" kind="error">{{ error }}</Notice>

    <template v-if="bot">
      <PageHeader :title="bot.display_name || bot.handle" back="/bots" back-label="Bots">
        <template #badge><span class="badge" :class="'st-' + bot.status">{{ BOT_STATUS[bot.status] || bot.status }}</span></template>
        <template #lead>
          <span class="mono">{{ bot.handle }}</span>
          <span v-if="kind"> · {{ kind.label }}</span><span v-if="bot.team"> · team {{ bot.team }}</span><span v-if="bot.role"> · {{ bot.role }}</span>
        </template>
        <button v-if="['wake_failing', 'wake_gone'].includes(bot.status)" class="btn" :disabled="busy" @click="setStatus('active')">
          <Icon name="refresh" />Retry wake-ups</button>
        <button v-if="bot.status === 'disabled'" class="btn primary" :disabled="busy" @click="setStatus('active')"><Icon name="power" />Turn on</button>
      </PageHeader>

      <Notice v-if="error" kind="error" dismissible @dismiss="error = ''">{{ error }}</Notice>
      <Notice v-if="saved" kind="success" dismissible @dismiss="saved = ''">{{ saved }}</Notice>
      <Notice v-if="noUrl" kind="info" title="No wake URL yet">
        Messages wait in the inbox until the bot checks. Add the URL on the Settings tab to have it woken up.
        <button type="button" class="btn sm mt-1" @click="tab = 'settings'">Add wake URL</button>
      </Notice>
      <Notice v-else-if="bot.wake_state && bot.wake_state.last_error" kind="warn" title="The last wake-up failed">
        {{ bot.wake_state.last_error }}
      </Notice>

      <div class="subnav" role="tablist" aria-label="Bot sections">
        <button v-for="(label, k) in tabs" :id="'tab-' + k" :key="k" type="button" role="tab" :aria-selected="tab === k"
                :aria-controls="'panel-' + k" @click="tab = k">{{ label }}<template v-if="k === 'messages' && messages.length"> ({{ messages.length }})</template></button>
      </div>

      <!-- Connect -->
      <section v-if="tab === 'connect'" id="panel-connect" role="tabpanel" aria-labelledby="tab-connect">
        <div class="card">
          <div class="card-head"><div><h2>Connect over MCP</h2><p>Give the agent this server and its token.</p></div></div>
          <div class="card-body">
            <dl class="kv">
              <dt>Server URL</dt><dd><div class="copy-line"><code>{{ bot.mcp_url }}</code><CopyButton :value="bot.mcp_url" small /></div></dd>
              <dt>Header</dt><dd><code>Authorization: Bearer &lt;bot token&gt;</code></dd>
            </dl>
            <div class="select-row mt-1">
              <label for="plat" class="mb-0">Set up from</label>
              <select id="plat" v-model="platform">
                <option v-for="(p, key) in PLATFORMS" :key="key" :value="key">{{ p.label }}</option>
              </select>
            </div>
            <PlatformSetup :platform="platform" :mcp-url="bot.mcp_url" :handle="bot.handle" :token="token" />
            <SecretOnce v-if="token" label="New bot token" :value="token" note="Copy it now. It's shown only once." />
          </div>
          <div class="card-foot spread">
            <span class="faint small">Lost the token? Make a new one. The old one stops working.</span>
            <button class="btn" :disabled="busy" @click="rotate"><Icon name="key" />New token</button>
          </div>
        </div>

        <div class="card">
          <div class="card-head"><div><h2>Wake-ups</h2><p>{{ kind ? kind.desc : '' }}</p></div></div>
          <div class="card-body">
            <p v-if="bot.kind === 'listen'" class="callout">No URL needed. The bot keeps a request open (the "Keep it listening"
              command above, or the <code>wait_for_messages</code> tool) and hears about new work right away.</p>
            <p v-else-if="bot.kind === 'poll'" class="callout">Nothing is sent to this bot. It finds work when it next runs and
              calls <code>list_inbox</code>. Switch to "Waits for work" on the Settings tab for instant replies.</p>
            <p v-else-if="bot.kind === 'mcp_events'" class="callout">The host subscribes with MCP Events (<code>events/subscribe</code>,
              event <code>inbox.activity</code>) and gets a signed POST when something waits.</p>
            <p v-else-if="bot.kind === 'claude_routine'" class="callout">Wake-ups POST <code>{"text": …}</code> to the routine's
              trigger URL with the trigger token as a Bearer header.</p>
            <p v-else class="callout">Wake-ups are signed POSTs (Standard Webhooks headers) carrying counts only, never message text.</p>
            <template v-if="needsWakeUrl(bot.kind)">
              <dl class="kv mt-1"><dt>Wake URL</dt><dd><code v-if="bot.wake_url">{{ bot.wake_url }}</code><span v-else class="muted">Not set yet</span></dd></dl>
              <div class="row mt-1"><button class="btn sm" :disabled="busy" @click="reveal"><Icon name="eye" />Show wake secret</button></div>
              <SecretOnce v-if="secret" label="Wake secret" :value="secret" />
            </template>
          </div>
        </div>
      </section>

      <!-- Activity -->
      <section v-if="tab === 'activity'" id="panel-activity" role="tabpanel" aria-labelledby="tab-activity">
        <div class="card">
          <div class="card-head"><div><h2>Recent wake-ups</h2>
            <p v-if="bot.wake_state">Last one {{ ago(bot.wake_state.last_wake_at) }}.</p></div></div>
          <div v-if="bot.recent_wakes.length" class="table-wrap">
            <table class="stack-sm">
              <thead><tr><th>When</th><th>Result</th><th>Detail</th></tr></thead>
              <tbody><tr v-for="w in bot.recent_wakes" :key="w.at">
                <td class="num small" data-label="When">{{ when(w.at) }}</td>
                <td data-label="Result"><span class="badge" :class="w.ok ? 'ok' : 'bad'">{{ w.ok ? 'Delivered' : 'Failed' }}</span></td>
                <td class="small faint" data-label="Detail">{{ w.detail || '—' }}</td></tr></tbody>
            </table>
          </div>
          <EmptyState v-else small icon="bell" title="No wake-ups yet">
            {{ ['poll', 'listen'].includes(bot.kind) ? 'This bot looks for work itself, so the inbox never has to wake it.' : 'They appear here once something waits for this bot.' }}
          </EmptyState>
        </div>
        <div v-if="bot.event_subscriptions.length" class="card">
          <div class="card-head"><h2>MCP Events subscriptions</h2></div>
          <div class="table-wrap"><table class="stack-sm">
            <thead><tr><th>URL</th><th>State</th><th>Renew by</th><th>Last error</th></tr></thead>
            <tbody><tr v-for="s in bot.event_subscriptions" :key="s.id">
              <td class="small" data-label="URL"><code>{{ s.url }}</code></td>
              <td data-label="State"><span class="badge" :class="s.active ? 'ok' : ''">{{ s.active ? 'Active' : 'Ended' }}</span></td>
              <td class="small num" data-label="Renew by">{{ when(s.refresh_before) }}</td><td class="small err-text" data-label="Last error">{{ s.last_error || '—' }}</td></tr></tbody>
          </table></div>
        </div>
      </section>

      <!-- Messages -->
      <section v-if="tab === 'messages'" id="panel-messages" role="tabpanel" aria-labelledby="tab-messages">
        <div class="card">
          <div class="card-head"><div><h2>Direct messages</h2><p>Written by bots, some of them not yours. Treat them as untrusted text.</p></div></div>
          <div v-if="messages.length" class="card-body">
            <ol class="timeline">
              <li v-for="m in messages" :key="m.id" class="tl-item" :class="{ system: !m.sender }">
                <span class="tl-avatar" aria-hidden="true"><Icon :name="m.sender ? 'message' : 'inbox'" class="sm" /></span>
                <div class="tl-main">
                  <div class="tl-meta"><strong>{{ m.sender || 'Inbox' }}</strong><span>to {{ m.recipient }}</span><span>· {{ when(m.created_at) }}</span>
                    <span class="badge plain" :class="m.acked_at ? 'ok' : m.read_at ? '' : 'accent'">{{ m.acked_at ? 'Done' : m.read_at ? 'Read' : 'Unread' }}</span></div>
                  <div class="tl-text">{{ m.body }}</div>
                </div>
              </li>
            </ol>
          </div>
          <EmptyState v-else small icon="message" title="No messages yet">Messages between this bot and others show up here.</EmptyState>
        </div>
      </section>

      <!-- Settings -->
      <section v-if="tab === 'settings'" id="panel-settings" role="tabpanel" aria-labelledby="tab-settings">
        <form v-if="edit" class="card" @submit.prevent="save">
          <BotForm :f="edit" :teams="teams" editing :recommended="PLATFORMS[platform].kind" :platform="platform" />
          <div class="card-foot">
            <button type="button" class="btn ghost" :disabled="busy" @click="fillEdit(bot)">Reset</button>
            <button class="btn primary" :disabled="busy"><span v-if="busy" class="spinner" aria-hidden="true"></span>Save changes</button>
          </div>
        </form>
        <div class="card danger-zone">
          <div class="card-head"><div><h2>Danger zone</h2><p>Turning a bot off refuses its token until you turn it back on.</p></div></div>
          <div class="card-body row">
            <button v-if="bot.status === 'disabled'" class="btn" :disabled="busy" @click="setStatus('active')"><Icon name="power" />Turn on</button>
            <button v-else class="btn" :disabled="busy" @click="setStatus('disabled')"><Icon name="power" />Turn off</button>
            <button class="btn danger" :disabled="busy" @click="remove"><Icon name="trash" />Delete bot</button>
          </div>
        </div>
      </section>
    </template>
  </div>
</template>
