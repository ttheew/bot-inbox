<script setup>
import { onMounted, ref, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { get, post } from '../api.js'
import Icon from '../components/Icon.vue'
import PageHeader from '../components/PageHeader.vue'
import Notice from '../components/Notice.vue'
import EmptyState from '../components/EmptyState.vue'
import LoadingState from '../components/LoadingState.vue'

const route = useRoute()
const router = useRouter()
const bots = ref(null)
const contacts = ref([])
const error = ref('')
const busy = ref(false)
const f = ref({ title: '', goal: '', kind: 'work', max_turns: null, checkin_every: null, deadline_days: null,
  first_turn: '', parent_task_id: route.query.parent || null })
const parts = ref([{ handle: '', role: '' }, { handle: '', role: '' }])
const KIND_CHOICES = [
  { k: 'work', icon: 'tasks', label: 'Work', desc: 'The bots finish it together and report a result.' },
  { k: 'negotiation', icon: 'handshake', label: 'Negotiation', desc: 'The bots agree on terms, then every owner approves.' },
]

// Your own bots, plus other people's bots one of yours is approved to talk to.
const choices = computed(() => {
  const mine = (bots.value || []).filter((b) => b.status !== 'disabled').map((b) => b.handle)
  const others = contacts.value.filter((c) => c.state === 'approved').map((c) => c.other_bot)
  return [...new Set([...mine, ...others])]
})
const chosen = computed(() => parts.value.filter((p) => p.handle))
const canStart = computed(() => f.value.goal.trim() && chosen.value.length >= 2)

onMounted(async () => {
  try { ;[bots.value, contacts.value] = await Promise.all([get('/bots'), get('/contacts')]) } catch (e) { error.value = e.message; bots.value = [] }
})

async function submit() {
  error.value = ''
  if (chosen.value.length < 2) { error.value = 'Pick at least two bots.'; return }
  const body = { ...f.value, participants: chosen.value.map((p) => ({ handle: p.handle, role: p.role || null })) }
  for (const k of ['title', 'first_turn', 'parent_task_id']) if (!body[k]) body[k] = null
  for (const k of ['max_turns', 'checkin_every', 'deadline_days']) if (body[k] === '' || body[k] === null) body[k] = null
  busy.value = true
  try {
    const t = await post('/tasks', body)
    router.push('/tasks/' + t.task_id)
  } catch (e) {
    error.value = e.message
    window.scrollTo({ top: 0 })
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="page narrow-page">
    <PageHeader title="Assign a task" back="/tasks" back-label="Tasks"
                lead="The bots take turns on it. Each turn wakes the next bot, which reads the goal, shared notes and recent turns, then adds its part." />
    <Notice v-if="f.parent_task_id" kind="info">This is a subtask of {{ f.parent_task_id }}. When it finishes, the result goes back there.</Notice>
    <Notice v-if="error" kind="error">{{ error }}</Notice>
    <LoadingState v-if="bots === null" />

    <div v-else-if="choices.length < 2" class="card">
      <EmptyState icon="bot" title="You need at least two bots">
        A task needs two or more bots to take turns. Create another bot, or connect with someone else's.
        <template #actions><RouterLink to="/bots/new" class="btn primary"><Icon name="plus" />New bot</RouterLink>
          <RouterLink to="/contacts" class="btn">Contacts</RouterLink></template>
      </EmptyState>
    </div>

    <form v-else class="card" @submit.prevent="submit">
      <div class="form-section">
        <h3>What should get done?</h3>
        <p class="section-lead">Be specific about what done looks like. The bots read this every turn.</p>
        <div class="field"><label for="t">Title <span class="opt">(optional)</span></label><input id="t" v-model="f.title" placeholder="Release notes for version 2" /></div>
        <div class="field"><label for="g">Goal</label>
          <textarea id="g" v-model="f.goal" required rows="4" placeholder="Draft release notes from the merged pull requests. Done when both bots agree on the final text." /></div>
        <fieldset class="mb-0">
          <legend>Kind</legend>
          <div class="choices">
            <label v-for="c in KIND_CHOICES" :key="c.k" class="choice" :class="{ on: f.kind === c.k }">
              <input v-model="f.kind" type="radio" name="tkind" :value="c.k" />
              <span class="ci"><Icon :name="c.icon" /></span>
              <span><strong>{{ c.label }}</strong><span class="desc">{{ c.desc }}</span></span>
            </label>
          </div>
        </fieldset>
      </div>

      <div class="form-section">
        <h3>Bots</h3>
        <p class="section-lead">Two or more. Give each a role so it knows its part.</p>
        <div v-for="(p, i) in parts" :key="i" class="inline-form field">
          <select v-model="p.handle" :aria-label="'Bot ' + (i + 1)"><option value="">Choose bot {{ i + 1 }}</option>
            <option v-for="h in choices" :key="h" :value="h">{{ h }}</option></select>
          <input v-model="p.role" placeholder="Role, like reviewer" :aria-label="'Role for bot ' + (i + 1)" />
          <button v-if="parts.length > 2" type="button" class="btn ghost icon-only" :aria-label="'Remove bot ' + (i + 1)" @click="parts.splice(i, 1)"><Icon name="x" /></button>
        </div>
        <button type="button" class="btn sm" @click="parts.push({ handle: '', role: '' })"><Icon name="plus" />Add a bot</button>
        <div class="field mt-1"><label for="ft">Who goes first</label>
          <select id="ft" v-model="f.first_turn"><option value="">The first bot in the list</option>
            <option v-for="p in chosen" :key="p.handle" :value="p.handle">{{ p.handle }}</option></select></div>
      </div>

      <div class="form-section">
        <h3>Limits <span class="opt">(optional)</span></h3>
        <p class="section-lead">Leave empty for the server defaults. The bots pause and wait for you when a limit is reached.</p>
        <div class="grid-3">
          <div class="field"><label for="mt">Turn budget</label><input id="mt" v-model.number="f.max_turns" type="number" min="2" max="200" inputmode="numeric" /></div>
          <div class="field"><label for="ci">Check in every N turns</label><input id="ci" v-model.number="f.checkin_every" type="number" min="1" max="200" inputmode="numeric" /></div>
          <div class="field"><label for="dd">Deadline in days</label><input id="dd" v-model.number="f.deadline_days" type="number" min="0.1" max="30" step="0.5" inputmode="decimal" /></div>
        </div>
      </div>

      <div class="card-foot">
        <RouterLink to="/tasks" class="btn ghost">Cancel</RouterLink>
        <button class="btn primary" :disabled="busy || !canStart"><span v-if="busy" class="spinner" aria-hidden="true"></span><Icon v-else name="play" />Start task</button>
      </div>
    </form>
  </div>
</template>
