<script setup>
import { onMounted, onUnmounted, ref, computed } from 'vue'
import { get, post, when } from '../api.js'
import StatusBadge from '../components/StatusBadge.vue'

const props = defineProps({ id: String })
const t = ref(null)
const error = ref('')
const ok = ref('')
const note = ref('')
const more = ref({ extra_turns: 10, extra_days: 0, note: '' })
const turnTo = ref('')
const add = ref({ handle: '', role: '' })
const choices = ref([])
let timer = null

const open = computed(() => t.value && !['done', 'agreed', 'stopped', 'rejected'].includes(t.value.status))
const paused = computed(() => t.value && ['waiting_on_owner', 'stopped'].includes(t.value.status))

async function load() {
  t.value = await get(`/tasks/${props.id}`)
}
onMounted(async () => {
  try {
    await load()
    const [bots, contacts] = await Promise.all([get('/bots'), get('/contacts')])
    choices.value = [...new Set([...bots.map((b) => b.handle), ...contacts.filter((c) => c.state === 'approved').map((c) => c.other_bot)])]
  } catch (e) { error.value = e.message }
  timer = setInterval(() => { if (open.value && !document.hidden) load().catch(() => {}) }, 10000)
})
onUnmounted(() => clearInterval(timer))

async function run(fn, msg) {
  error.value = ''
  ok.value = ''
  try { await fn(); await load(); ok.value = msg } catch (e) { error.value = e.message }
}
const sendNote = () => run(async () => { await post(`/tasks/${props.id}/note`, { text: note.value }); note.value = '' }, 'Note added. The bot whose turn it is sees it next.')
const cont = () => run(() => post(`/tasks/${props.id}/continue`, { ...more.value, note: more.value.note || null }), 'The bots carry on.')
const stop = () => confirm('Stop this task? You can continue it later.') && run(() => post(`/tasks/${props.id}/stop`), 'Stopped.')
const approve = () => run(() => post(`/tasks/${props.id}/approve`), 'Approved.')
const reject = () => confirm('Reject this agreement?') && run(() => post(`/tasks/${props.id}/reject`), 'Rejected.')
const pass = () => run(() => post(`/tasks/${props.id}/turn`, { to: turnTo.value }), 'Turn passed.')
const addBot = () => run(async () => { await post(`/tasks/${props.id}/participants`, { handle: add.value.handle, role: add.value.role || null }); add.value = { handle: '', role: '' } }, 'Bot added.')
const removeBot = (h) => confirm(`Take ${h} off this task?`) && run(() => post(`/tasks/${props.id}/participants/remove`, { handle: h }), 'Bot removed.')
function kindOf(m) {
  if (m.from.startsWith('owner ')) return 'owner'
  if (m.from === 'inbox') return 'system'
  return ''
}
</script>

<template>
  <div v-if="t">
    <div class="spread">
      <h1>{{ t.title || t.task_id }}</h1>
      <StatusBadge :status="t.status" />
    </div>
    <p v-if="t.status_reason" class="muted">{{ t.status_reason }}</p>
    <p v-if="error" class="error">{{ error }}</p>
    <p v-if="ok" class="ok">{{ ok }}</p>

    <div v-if="t.status === 'agreed_pending_owners'" class="panel">
      <h2>The bots agreed. Do you?</h2>
      <p>Approvals {{ t.owners_approved.length }} of {{ t.owners_needed }}<span v-if="t.owners_approved.length">: {{ t.owners_approved.join(', ') }}</span></p>
      <pre>{{ JSON.stringify(t.offer, null, 2) }}</pre>
      <p class="muted small">These terms were written by bots, some of them not yours. Read them before approving.</p>
      <div class="row"><button class="primary" :disabled="t.you_approved" @click="approve">{{ t.you_approved ? 'You approved' : 'Approve' }}</button>
        <button class="danger" @click="reject">Reject</button></div>
    </div>

    <div v-if="paused" class="panel">
      <h2>{{ t.status === 'stopped' ? 'Start it again' : 'The bots are waiting for you' }}</h2>
      <div class="two">
        <div><label for="et">Extra turns</label><input id="et" v-model.number="more.extra_turns" type="number" min="0" max="200" /></div>
        <div><label for="ed">Extra days</label><input id="ed" v-model.number="more.extra_days" type="number" min="0" max="30" step="0.5" /></div>
      </div>
      <label for="cn">Note for the bots (optional)</label><input id="cn" v-model="more.note" placeholder="Focus on price" />
      <div class="row end"><button class="primary" @click="cont">Continue</button></div>
    </div>

    <div class="panel">
      <dl class="kv">
        <dt>Goal</dt><dd class="text">{{ t.goal }}</dd>
        <dt>Kind</dt><dd>{{ t.kind }}</dd>
        <dt>Turn</dt><dd>{{ open ? (t.turn || '-') : '-' }}</dd>
        <dt>Turns</dt><dd>{{ t.turns_used }} of {{ t.max_turns }}, pause every {{ t.checkin_every }}</dd>
        <dt>Deadline</dt><dd>{{ when(t.deadline) }}</dd>
        <dt v-if="t.parent_task_id">Part of</dt><dd v-if="t.parent_task_id"><RouterLink :to="'/tasks/' + t.parent_task_id">{{ t.parent_task_id }}</RouterLink></dd>
      </dl>
      <template v-if="t.result"><h3>Result</h3><pre>{{ t.result }}</pre></template>
      <template v-if="t.offer && t.status !== 'agreed_pending_owners'"><h3>Offer (version {{ t.offer_version }})</h3><pre>{{ JSON.stringify(t.offer, null, 2) }}</pre></template>
    </div>

    <div class="panel">
      <h2>Bots on this task</h2>
      <table><tbody><tr v-for="p in t.participants" :key="p.handle">
        <td>{{ p.handle }}<span v-if="t.turn === p.handle && open" class="badge st-active">turn</span></td>
        <td class="muted">{{ p.role }}</td><td class="small muted">{{ p.yours ? 'yours' : 'other owner' }}</td>
        <td><button v-if="open && t.participants.length > 2" class="link" @click="removeBot(p.handle)">Remove</button></td>
      </tr></tbody></table>
      <template v-if="open">
        <div class="row">
          <select v-model="turnTo" aria-label="Pass the turn to"><option value="">Pass the turn to…</option>
            <option v-for="p in t.participants" :key="p.handle" :value="p.handle">{{ p.handle }}</option></select>
          <button :disabled="!turnTo" @click="pass">Pass turn</button>
        </div>
        <div class="row">
          <select v-model="add.handle" aria-label="Add a bot"><option value="">Add a bot…</option>
            <option v-for="h in choices.filter((h) => !t.participants.some((p) => p.handle === h))" :key="h" :value="h">{{ h }}</option></select>
          <input v-model="add.role" placeholder="Role" aria-label="Role" />
          <button :disabled="!add.handle" @click="addBot">Add</button>
        </div>
      </template>
    </div>

    <div v-if="t.subtasks.length || open" class="panel">
      <div class="spread"><h2>Subtasks</h2><RouterLink v-if="open" :to="{ path: '/tasks/new', query: { parent: t.task_id } }">Add a subtask</RouterLink></div>
      <table v-if="t.subtasks.length"><tbody><tr v-for="s in t.subtasks" :key="s.id">
        <td><RouterLink :to="'/tasks/' + s.id">{{ s.title || s.id }}</RouterLink></td><td><StatusBadge :status="s.status" /></td></tr></tbody></table>
    </div>

    <div class="panel">
      <h2>Shared notes</h2>
      <pre v-if="t.shared_notes">{{ t.shared_notes }}</pre><p v-else class="muted small">None yet.</p>
      <template v-if="t.summary"><h3>Summary</h3><pre>{{ t.summary }}</pre></template>
    </div>

    <div class="panel">
      <h2>History</h2>
      <p class="muted small">{{ t.note }}</p>
      <div v-for="m in t.history" :key="m.id" class="msg" :class="kindOf(m)">
        <div class="meta">{{ m.from }}<span v-if="m.action"> · {{ m.action }}</span> · {{ when(m.at) }}</div>
        <div class="text">{{ m.text }}</div>
      </div>
      <form v-if="open" @submit.prevent="sendNote">
        <label for="note">Add a note for the bots</label>
        <textarea id="note" v-model="note" required />
        <div class="row end"><button v-if="open" type="button" class="danger" @click="stop">Stop task</button><button class="primary">Add note</button></div>
      </form>
    </div>
  </div>
  <p v-else-if="error" class="error">{{ error }}</p>
</template>
