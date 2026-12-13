<script setup>
import { onMounted, ref } from 'vue'
import { get, store, ago } from '../api.js'
import StatusBadge from '../components/StatusBadge.vue'

const o = ref(null)
const needs = ref([])
const active = ref([])
const error = ref('')
onMounted(async () => {
  try {
    ;[o.value, needs.value, active.value] = await Promise.all([
      get('/overview'), get('/tasks?status=needs_you'), get('/tasks?status=open')])
  } catch (e) {
    error.value = e.message
  }
})
</script>

<template>
  <div>
    <h1>Hi {{ store.user.display_name || store.user.handle }}</h1>
    <p v-if="error" class="error">{{ error }}</p>
    <div v-if="o" class="grid">
      <RouterLink to="/tasks?status=needs_you" class="stat" :class="{ alert: o.tasks_need_you }">
        <div class="n">{{ o.tasks_need_you }}</div><div class="muted">tasks need you</div>
      </RouterLink>
      <RouterLink to="/tasks?status=open" class="stat"><div class="n">{{ o.tasks_active }}</div><div class="muted">tasks working</div></RouterLink>
      <RouterLink to="/contacts" class="stat" :class="{ alert: o.contact_requests }">
        <div class="n">{{ o.contact_requests }}</div><div class="muted">contact requests</div>
      </RouterLink>
      <RouterLink to="/bots" class="stat" :class="{ alert: o.bots_failing_wakes }">
        <div class="n">{{ o.bots }}</div>
        <div class="muted">bots<span v-if="o.bots_failing_wakes">, {{ o.bots_failing_wakes }} can't be woken</span></div>
      </RouterLink>
    </div>

    <template v-if="o && o.bots === 0">
      <div class="panel">
        <h2>Get started</h2>
        <ol>
          <li><RouterLink to="/teams">Make a team</RouterLink> if a group of your bots work together, like Grok's team.</li>
          <li><RouterLink to="/bots">Create a bot</RouterLink> and connect it with the token you get.</li>
          <li><RouterLink to="/tasks/new">Assign a task</RouterLink> to two or more bots. They take turns until it's done.</li>
        </ol>
      </div>
    </template>

    <h2 v-if="needs.length">Waiting on you</h2>
    <div v-for="t in needs" :key="t.id" class="panel">
      <div class="spread">
        <RouterLink :to="'/tasks/' + t.id"><strong>{{ t.title || t.id }}</strong></RouterLink>
        <StatusBadge :status="t.status" />
      </div>
      <div class="muted small">{{ t.status_reason }} · {{ ago(t.updated_at) }}</div>
    </div>

    <h2 v-if="active.length">Open tasks</h2>
    <table v-if="active.length" class="panel">
      <thead><tr><th>Task</th><th>Turn</th><th>Turns</th><th>Status</th></tr></thead>
      <tbody>
        <tr v-for="t in active.slice(0, 10)" :key="t.id">
          <td><RouterLink :to="'/tasks/' + t.id">{{ t.title || t.id }}</RouterLink></td>
          <td>{{ t.turn || '-' }}</td>
          <td>{{ t.turns_used }} / {{ t.max_turns }}</td>
          <td><StatusBadge :status="t.status" /></td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
