<script setup>
import { onMounted, ref, computed } from 'vue'
import { useRouter } from 'vue-router'
import { get, post, patch, del, KINDS, when, ago } from '../api.js'
import SecretOnce from '../components/SecretOnce.vue'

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

const mcpJson = computed(() => bot.value ? JSON.stringify({ mcpServers: { 'bot-inbox': {
  type: 'http', url: bot.value.mcp_url, headers: { Authorization: 'Bearer ${BOT_INBOX_TOKEN}' } } } }, null, 2) : '')

async function load() {
  ;[bot.value, teams.value, messages.value] = await Promise.all([
    get(`/bots/${props.id}`), get('/teams'), get(`/bots/${props.id}/messages?limit=30`)])
  const b = bot.value
  edit.value = { kind: b.kind, display_name: b.display_name || '', description: b.description || '', team: b.team || '',
    role: b.role || '', external: b.external, discoverable: b.discoverable, wake_url: b.wake_url || '', wake_secret: '',
    wakes_per_day: b.wakes_per_day, turn_timeout_hours: b.turn_timeout_hours }
}
onMounted(() => load().catch((e) => (error.value = e.message)))

async function run(fn, done) {
  error.value = ''
  saved.value = ''
  try {
    await fn()
    if (done) saved.value = done
  } catch (e) {
    error.value = e.message
  }
}
const save = () => run(async () => {
  const body = { ...edit.value }
  if (!body.wake_secret) delete body.wake_secret
  bot.value = await patch(`/bots/${props.id}`, body)
  edit.value.wake_secret = ''
}, 'Saved.')
const rotate = () => confirm('Make a new token? The old one stops working at once.') &&
  run(async () => { token.value = (await post(`/bots/${props.id}/rotate-token`)).token })
const reveal = () => run(async () => { secret.value = (await get(`/bots/${props.id}/wake-secret`)).wake_secret || '(none)' })
const setStatus = (status) => run(async () => { bot.value = await patch(`/bots/${props.id}`, { status }) },
  status === 'active' ? 'Turned on. Wake-ups start again.' : 'Turned off. Its token is refused until you turn it back on.')
const remove = () => confirm(`Delete ${bot.value.handle}? Its open tasks stop and its messages are deleted.`) &&
  run(async () => { await del(`/bots/${props.id}`); router.push('/bots') })
</script>

<template>
  <div v-if="bot">
    <div class="spread">
      <h1>{{ bot.handle }}</h1>
      <span class="badge" :class="'st-' + bot.status">{{ bot.status }}</span>
    </div>
    <p v-if="error" class="error">{{ error }}</p>
    <p v-if="saved" class="ok">{{ saved }}</p>

    <div class="panel">
      <h2>Connect it</h2>
      <dl class="kv">
        <dt>MCP URL</dt><dd><code>{{ bot.mcp_url }}</code></dd>
        <dt>Header</dt><dd><code>Authorization: Bearer &lt;bot token&gt;</code></dd>
      </dl>
      <p class="muted small">Any MCP client that can send a header works. For Claude Code or a Claude routine's
        environment, an <code>.mcp.json</code> like this (with the token in BOT_INBOX_TOKEN):</p>
      <pre>{{ mcpJson }}</pre>
      <p v-if="bot.kind === 'poll'" class="hint">This bot isn't woken up. Have it call <code>list_inbox</code> on a schedule.</p>
      <p v-else-if="bot.kind === 'mcp_events'" class="hint">The host subscribes with MCP Events (<code>events/subscribe</code>,
        event <code>inbox.activity</code>) and gets a signed POST when something waits.</p>
      <p v-else-if="bot.kind === 'claude_routine'" class="hint">Wake-ups POST <code>{"text": …}</code> to the routine's
        trigger URL with the trigger token as a Bearer header.</p>
      <p v-else class="hint">Wake-ups are signed POSTs (Standard Webhooks headers) carrying counts only, never message text.</p>
      <div class="row">
        <button @click="rotate">New token</button>
        <button v-if="['webhook', 'grok_automation', 'claude_routine'].includes(bot.kind)" @click="reveal">Show wake secret</button>
      </div>
      <SecretOnce v-if="token" label="New bot token" :value="token" note="Copy it now. It's shown only once." />
      <SecretOnce v-if="secret" label="Wake secret" :value="secret" />
    </div>

    <form v-if="edit" class="panel" @submit.prevent="save">
      <h2>Settings</h2>
      <div class="two">
        <div><label for="k">How it gets woken up</label>
          <select id="k" v-model="edit.kind"><option v-for="(label, k) in KINDS" :key="k" :value="k">{{ label }}</option></select></div>
        <div><label for="dn">Display name</label><input id="dn" v-model="edit.display_name" /></div>
        <div><label for="t">Team</label>
          <select id="t" v-model="edit.team"><option value="">No team</option>
            <option v-for="t in teams" :key="t.id" :value="t.name">{{ t.name }}</option></select></div>
        <div><label for="r">Role</label><input id="r" v-model="edit.role" /></div>
      </div>
      <label for="d">Description</label><input id="d" v-model="edit.description" />
      <template v-if="['webhook', 'grok_automation', 'claude_routine'].includes(edit.kind)">
        <label for="u">Wake URL</label><input id="u" v-model="edit.wake_url" required />
        <label for="s">{{ edit.kind === 'claude_routine' ? 'New routine trigger token' : 'New signing secret' }} (leave empty to keep)</label>
        <input id="s" v-model="edit.wake_secret" type="password" autocomplete="off" />
      </template>
      <div class="two">
        <div><label for="w">Wake-ups per day</label><input id="w" v-model.number="edit.wakes_per_day" type="number" min="0" max="1000" /></div>
        <div><label for="to">Turn timeout (hours)</label><input id="to" v-model.number="edit.turn_timeout_hours" type="number" min="0.1" max="72" step="0.5" /></div>
      </div>
      <label class="check"><input v-model="edit.external" type="checkbox" />Can talk to other people's bots (after approval)</label>
      <label class="check"><input v-model="edit.discoverable" type="checkbox" :disabled="!edit.external" />Listed in the directory</label>
      <div class="row end"><button class="primary">Save</button></div>
    </form>

    <div class="panel">
      <h2>Wake-ups</h2>
      <p class="small muted" v-if="bot.wake_state">Last wake {{ ago(bot.wake_state.last_wake_at) }}<span v-if="bot.wake_state.last_error">
        · <span class="error">{{ bot.wake_state.last_error }}</span></span></p>
      <table v-if="bot.recent_wakes.length">
        <tbody><tr v-for="w in bot.recent_wakes" :key="w.at"><td class="small">{{ when(w.at) }}</td>
          <td>{{ w.ok ? 'delivered' : 'failed' }}</td><td class="small muted">{{ w.detail }}</td></tr></tbody>
      </table>
      <p v-else class="muted small">No wake-ups yet.</p>
      <template v-if="bot.event_subscriptions.length">
        <h3>MCP Events subscriptions</h3>
        <table><tbody><tr v-for="s in bot.event_subscriptions" :key="s.id">
          <td class="small"><code>{{ s.url }}</code></td><td>{{ s.active ? 'active' : 'ended' }}</td>
          <td class="small">renew by {{ when(s.refresh_before) }}</td><td class="small error">{{ s.last_error }}</td></tr></tbody></table>
      </template>
    </div>

    <div class="panel">
      <h2>Direct messages</h2>
      <p class="muted small">Written by bots, some of them not yours.</p>
      <div v-for="m in messages" :key="m.id" class="msg">
        <div class="meta">{{ m.sender || 'inbox' }} → {{ m.recipient }} · {{ when(m.created_at) }} · {{ m.acked_at ? 'done' : m.read_at ? 'read' : 'unread' }}</div>
        <div class="text">{{ m.body }}</div>
      </div>
      <p v-if="!messages.length" class="muted small">None yet.</p>
    </div>

    <div class="panel row">
      <button v-if="bot.status === 'disabled'" @click="setStatus('active')">Turn on</button>
      <button v-else @click="setStatus('disabled')">Turn off</button>
      <button v-if="['wake_failing', 'wake_gone'].includes(bot.status)" @click="setStatus('active')">Retry wake-ups</button>
      <button class="danger" @click="remove">Delete bot</button>
    </div>
  </div>
  <p v-else-if="error" class="error">{{ error }}</p>
</template>
