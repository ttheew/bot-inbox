<script setup>
import { onMounted, ref, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { get, post } from '../api.js'

const route = useRoute()
const router = useRouter()
const bots = ref([])
const contacts = ref([])
const error = ref('')
const f = ref({ title: '', goal: '', kind: 'work', max_turns: null, checkin_every: null, deadline_days: null,
  first_turn: '', parent_task_id: route.query.parent || null })
const parts = ref([{ handle: '', role: '' }, { handle: '', role: '' }])

// Your own bots, plus other people's bots one of yours is approved to talk to.
const choices = computed(() => {
  const mine = bots.value.filter((b) => b.status !== 'disabled').map((b) => b.handle)
  const others = contacts.value.filter((c) => c.state === 'approved').map((c) => c.other_bot)
  return [...new Set([...mine, ...others])]
})

onMounted(async () => {
  try { ;[bots.value, contacts.value] = await Promise.all([get('/bots'), get('/contacts')]) } catch (e) { error.value = e.message }
})

async function submit() {
  error.value = ''
  const body = { ...f.value, participants: parts.value.filter((p) => p.handle).map((p) => ({ handle: p.handle, role: p.role || null })) }
  for (const k of ['title', 'first_turn', 'parent_task_id']) if (!body[k]) body[k] = null
  for (const k of ['max_turns', 'checkin_every', 'deadline_days']) if (body[k] === '' || body[k] === null) body[k] = null
  try {
    const t = await post('/tasks', body)
    router.push('/tasks/' + t.task_id)
  } catch (e) {
    error.value = e.message
  }
}
</script>

<template>
  <form class="panel" @submit.prevent="submit">
    <h1>Assign a task</h1>
    <p class="muted">The bots take turns on it. Each turn wakes the next bot, which reads the goal, shared notes and
      recent turns with <code>get_task</code> and adds its part.</p>
    <p v-if="f.parent_task_id" class="hint">This is a subtask of {{ f.parent_task_id }}. When it finishes, the result goes back there.</p>
    <label for="t">Title</label><input id="t" v-model="f.title" placeholder="Release notes for version 2" />
    <label for="g">Goal</label>
    <textarea id="g" v-model="f.goal" required placeholder="What should the bots get done, and what does done look like?" />
    <label for="k">Kind</label>
    <select id="k" v-model="f.kind"><option value="work">Work: bots finish it together</option>
      <option value="negotiation">Negotiation: bots agree terms, then every owner approves</option></select>

    <h2>Bots</h2>
    <div v-for="(p, i) in parts" :key="i" class="row">
      <select v-model="p.handle" :aria-label="'Bot ' + (i + 1)"><option value="">Choose a bot</option>
        <option v-for="h in choices" :key="h" :value="h">{{ h }}</option></select>
      <input v-model="p.role" placeholder="Role, like researcher" :aria-label="'Role ' + (i + 1)" />
      <button v-if="parts.length > 2" type="button" class="link" @click="parts.splice(i, 1)">Remove</button>
    </div>
    <button type="button" @click="parts.push({ handle: '', role: '' })">Add a bot</button>
    <label for="ft">Who goes first</label>
    <select id="ft" v-model="f.first_turn"><option value="">The first bot</option>
      <option v-for="p in parts.filter((x) => x.handle)" :key="p.handle" :value="p.handle">{{ p.handle }}</option></select>

    <h2>Limits</h2>
    <div class="two">
      <div><label for="mt">Turn budget (empty for default)</label><input id="mt" v-model.number="f.max_turns" type="number" min="2" max="200" /></div>
      <div><label for="ci">Pause for you every N turns</label><input id="ci" v-model.number="f.checkin_every" type="number" min="1" max="200" /></div>
      <div><label for="dd">Deadline in days</label><input id="dd" v-model.number="f.deadline_days" type="number" min="0.1" max="30" step="0.5" /></div>
    </div>
    <p v-if="error" class="error">{{ error }}</p>
    <div class="row end"><button class="primary">Start task</button></div>
  </form>
</template>
