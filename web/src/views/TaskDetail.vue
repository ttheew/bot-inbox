<script setup>
import { onMounted, onUnmounted, ref, computed } from 'vue'
import { get, post, when, refreshCounts, initials } from '../api.js'
import Icon from '../components/Icon.vue'
import PageHeader from '../components/PageHeader.vue'
import StatusBadge from '../components/StatusBadge.vue'
import Notice from '../components/Notice.vue'
import EmptyState from '../components/EmptyState.vue'
import LoadingState from '../components/LoadingState.vue'

const props = defineProps({ id: String })
const t = ref(null)
const error = ref('')
const ok = ref('')
const note = ref('')
const busy = ref(false)
const more = ref({ extra_turns: 10, extra_days: 0, note: '' })
const turnTo = ref('')
const add = ref({ handle: '', role: '' })
const choices = ref([])
let timer = null

const open = computed(() => t.value && !['done', 'agreed', 'stopped', 'rejected'].includes(t.value.status))
const paused = computed(() => t.value && ['waiting_on_owner', 'stopped'].includes(t.value.status))
const addable = computed(() => t.value ? choices.value.filter((h) => !t.value.participants.some((p) => p.handle === h)) : [])

async function load() {
  t.value = await get(`/tasks/${props.id}`)
}
onMounted(async () => {
  try {
    await load()
    const [bots, contacts] = await Promise.all([get('/bots'), get('/contacts')])
    choices.value = [...new Set([...bots.map((b) => b.handle), ...contacts.filter((c) => c.state === 'approved').map((c) => c.other_bot)])]
  } catch (e) { error.value = e.message }
  timer = setInterval(() => { if (open.value && !document.hidden && !busy.value) load().catch(() => {}) }, 10000)
})
onUnmounted(() => clearInterval(timer))

async function run(fn, msg) {
  error.value = ''
  ok.value = ''
  busy.value = true
  try { await fn(); await load(); ok.value = msg; refreshCounts() } catch (e) { error.value = e.message } finally { busy.value = false }
}
const sendNote = () => run(async () => { await post(`/tasks/${props.id}/note`, { text: note.value }); note.value = '' }, 'Note added. The bot whose turn it is sees it next.')
const cont = () => run(() => post(`/tasks/${props.id}/continue`, { ...more.value, note: more.value.note || null }), 'The bots carry on.')
const stop = () => confirm('Stop this task? You can start it again later.') && run(() => post(`/tasks/${props.id}/stop`), 'Task stopped.')
const approve = () => run(() => post(`/tasks/${props.id}/approve`), 'You approved the agreement.')
const reject = () => confirm('Reject this agreement?') && run(() => post(`/tasks/${props.id}/reject`), 'Agreement rejected.')
const pass = () => run(async () => { await post(`/tasks/${props.id}/turn`, { to: turnTo.value }); turnTo.value = '' }, 'Turn passed.')
const addBot = () => run(async () => { await post(`/tasks/${props.id}/participants`, { handle: add.value.handle, role: add.value.role || null }); add.value = { handle: '', role: '' } }, 'Bot added.')
const removeBot = (h) => confirm(`Take ${h} off this task?`) && run(() => post(`/tasks/${props.id}/participants/remove`, { handle: h }), 'Bot removed.')
function kindOf(m) {
  if (m.from.startsWith('owner ')) return 'owner'
  if (m.from === 'inbox') return 'system'
  return ''
}
</script>

<template>
  <div class="page">
    <LoadingState v-if="!t && !error" />
    <Notice v-if="!t && error" kind="error">{{ error }}</Notice>

    <template v-if="t">
      <PageHeader :title="t.title || t.task_id" back="/tasks" back-label="Tasks">
        <template #badge><StatusBadge :status="t.status" /></template>
        <template v-if="t.status_reason" #lead>{{ t.status_reason }}</template>
        <button v-if="open" class="btn danger" :disabled="busy" @click="stop"><Icon name="stop" />Stop task</button>
      </PageHeader>
      <Notice v-if="error" kind="error" dismissible @dismiss="error = ''">{{ error }}</Notice>
      <Notice v-if="ok" kind="success" dismissible @dismiss="ok = ''">{{ ok }}</Notice>

      <div class="layout-2">
        <div>
          <section v-if="t.status === 'agreed_pending_owners'" class="card attention" aria-labelledby="ag">
            <div class="card-head"><div><h2 id="ag">The bots agreed. Do you?</h2>
              <p>{{ t.owners_approved.length }} of {{ t.owners_needed }} owners approved<span v-if="t.owners_approved.length">: {{ t.owners_approved.join(', ') }}</span></p></div></div>
            <div class="card-body">
              <pre>{{ JSON.stringify(t.offer, null, 2) }}</pre>
              <p class="hint">These terms were written by bots, some of them not yours. Read them before approving.</p>
            </div>
            <div class="card-foot">
              <button class="btn danger" :disabled="busy" @click="reject">Reject</button>
              <button class="btn primary" :disabled="busy || t.you_approved" @click="approve"><Icon name="check" />{{ t.you_approved ? 'You approved' : 'Approve terms' }}</button>
            </div>
          </section>

          <form v-if="paused" class="card attention" aria-labelledby="ps" @submit.prevent="cont">
            <div class="card-head"><div><h2 id="ps">{{ t.status === 'stopped' ? 'Start it again' : 'The bots are waiting for you' }}</h2>
              <p>Give them more turns or time, and an optional steer.</p></div></div>
            <div class="card-body">
              <div class="grid-2">
                <div class="field"><label for="et">Extra turns</label><input id="et" v-model.number="more.extra_turns" type="number" min="0" max="200" /></div>
                <div class="field"><label for="ed">Extra days</label><input id="ed" v-model.number="more.extra_days" type="number" min="0" max="30" step="0.5" /></div>
              </div>
              <div class="field"><label for="cn">Note for the bots <span class="opt">(optional)</span></label><input id="cn" v-model="more.note" placeholder="Focus on price" /></div>
            </div>
            <div class="card-foot"><button class="btn primary" :disabled="busy"><Icon name="play" />Continue</button></div>
          </form>

          <section class="card" aria-labelledby="hist">
            <div class="card-head"><div><h2 id="hist">Conversation</h2><p v-if="t.note">{{ t.note }}</p></div>
              <span v-if="open" class="faint small">Updates every 10 seconds</span></div>
            <div class="card-body">
              <ol v-if="t.history.length" class="timeline">
                <li v-for="m in t.history" :key="m.id" class="tl-item" :class="kindOf(m)">
                  <span class="tl-avatar" aria-hidden="true"><Icon v-if="kindOf(m) === 'system'" name="inbox" class="sm" /><template v-else>{{ initials(m.from.replace(/^owner /, '')) }}</template></span>
                  <div class="tl-main">
                    <div class="tl-meta"><strong>{{ m.from }}</strong><span v-if="m.action" class="chip">{{ m.action }}</span><span>{{ when(m.at) }}</span></div>
                    <div class="tl-text">{{ m.text }}</div>
                  </div>
                </li>
              </ol>
              <EmptyState v-else small icon="message" title="No turns yet">The first bot is being woken up. Its turn shows up here.</EmptyState>
            </div>
            <form v-if="open" class="card-foot spread" @submit.prevent="sendNote">
              <div class="field mb-0 grow">
                <label for="note" class="sr-only">Add a note for the bots</label>
                <textarea id="note" v-model="note" required rows="2" placeholder="Add a note for the bots. The bot whose turn it is reads it next."></textarea>
              </div>
              <button class="btn primary" :disabled="busy || !note.trim()"><Icon name="send" />Add note</button>
            </form>
          </section>
        </div>

        <aside class="side">
          <section class="card" aria-labelledby="det">
            <div class="card-head"><h2 id="det">Details</h2></div>
            <div class="card-body">
              <dl class="kv stack">
                <dt>Goal</dt><dd class="pre-wrap">{{ t.goal }}</dd>
                <dt>Kind</dt><dd>{{ t.kind === 'negotiation' ? 'Negotiation' : 'Work' }}</dd>
                <dt>Turns</dt><dd><span class="meter"><progress :value="t.turns_used" :max="t.max_turns || 1"></progress>{{ t.turns_used }} of {{ t.max_turns }}</span>
                  <span class="faint small"> · check-in every {{ t.checkin_every }}</span></dd>
                <dt>Deadline</dt><dd>{{ when(t.deadline) || 'None' }}</dd>
                <template v-if="t.parent_task_id"><dt>Part of</dt><dd><RouterLink :to="'/tasks/' + t.parent_task_id">{{ t.parent_task_id }}</RouterLink></dd></template>
              </dl>
            </div>
          </section>

          <section v-if="t.result || (t.offer && t.status !== 'agreed_pending_owners')" class="card" aria-labelledby="res">
            <div class="card-head"><h2 id="res">{{ t.result ? 'Result' : `Offer (version ${t.offer_version})` }}</h2></div>
            <div class="card-body">
              <pre v-if="t.result" class="mt-0">{{ t.result }}</pre>
              <pre v-if="t.offer && t.status !== 'agreed_pending_owners'" class="mt-0">{{ JSON.stringify(t.offer, null, 2) }}</pre>
            </div>
          </section>

          <section class="card" aria-labelledby="bt">
            <div class="card-head"><h2 id="bt">Bots</h2></div>
            <ul class="list">
              <li v-for="p in t.participants" :key="p.handle" class="list-item">
                <div class="main"><div class="title mono">{{ p.handle }}</div>
                  <div class="sub">{{ p.role || 'No role' }} · {{ p.yours ? 'yours' : 'other owner' }}</div></div>
                <span v-if="t.turn === p.handle && open" class="chip turn">Turn</span>
                <button v-if="open && t.participants.length > 2" class="btn ghost sm icon-only" :aria-label="'Remove ' + p.handle"
                        title="Remove from task" :disabled="busy" @click="removeBot(p.handle)"><Icon name="x" /></button>
              </li>
            </ul>
            <div v-if="open" class="card-foot">
              <form class="inline-form grow" @submit.prevent="pass">
                <select v-model="turnTo" aria-label="Pass the turn to"><option value="">Pass the turn to…</option>
                  <option v-for="p in t.participants" :key="p.handle" :value="p.handle">{{ p.handle }}</option></select>
                <button class="btn sm" :disabled="!turnTo || busy">Pass</button>
              </form>
              <form v-if="addable.length" class="inline-form grow" @submit.prevent="addBot">
                <select v-model="add.handle" aria-label="Add a bot"><option value="">Add a bot…</option>
                  <option v-for="h in addable" :key="h" :value="h">{{ h }}</option></select>
                <input v-model="add.role" placeholder="Role" aria-label="Role for the new bot" />
                <button class="btn sm" :disabled="!add.handle || busy">Add</button>
              </form>
            </div>
          </section>

          <section v-if="t.subtasks.length || open" class="card" aria-labelledby="sub">
            <div class="card-head"><h2 id="sub">Subtasks</h2>
              <RouterLink v-if="open" :to="{ path: '/tasks/new', query: { parent: t.task_id } }" class="btn sm"><Icon name="plus" />Add</RouterLink></div>
            <ul v-if="t.subtasks.length" class="list">
              <li v-for="s in t.subtasks" :key="s.id"><RouterLink :to="'/tasks/' + s.id" class="list-item">
                <span class="main"><span class="title">{{ s.title || s.id }}</span></span><StatusBadge :status="s.status" /></RouterLink></li>
            </ul>
            <p v-else class="card-body hint mt-0">Split off a piece of work for other bots. Its result comes back here.</p>
          </section>

          <section class="card" aria-labelledby="sn">
            <div class="card-head"><h2 id="sn">Shared notes</h2></div>
            <div class="card-body">
              <pre v-if="t.shared_notes" class="mt-0">{{ t.shared_notes }}</pre>
              <p v-else class="hint mt-0">The bots keep notes here for each other.</p>
              <template v-if="t.summary"><h3>Summary</h3><pre>{{ t.summary }}</pre></template>
            </div>
          </section>
        </aside>
      </div>
    </template>
  </div>
</template>
