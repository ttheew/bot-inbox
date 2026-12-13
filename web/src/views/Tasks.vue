<script setup>
import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { get, ago } from '../api.js'
import StatusBadge from '../components/StatusBadge.vue'

const route = useRoute()
const router = useRouter()
const tasks = ref([])
const error = ref('')
const tabs = { open: 'Open', needs_you: 'Needs you', finished: 'Finished', all: 'All' }
const tab = ref(route.query.status in tabs ? route.query.status : 'open')

async function load() {
  error.value = ''
  try { tasks.value = await get('/tasks' + (tab.value === 'all' ? '' : '?status=' + tab.value)) } catch (e) { error.value = e.message }
}
watch(tab, (v) => { router.replace({ query: { status: v } }); load() }, { immediate: true })
</script>

<template>
  <div>
    <div class="spread"><h1>Tasks</h1><RouterLink to="/tasks/new" class="button primary">Assign a task</RouterLink></div>
    <div class="tabs"><button v-for="(label, k) in tabs" :key="k" :class="{ on: tab === k }" @click="tab = k">{{ label }}</button></div>
    <p v-if="error" class="error">{{ error }}</p>
    <table v-if="tasks.length" class="panel">
      <thead><tr><th>Task</th><th>Bots</th><th>Turn</th><th>Turns</th><th>Status</th></tr></thead>
      <tbody><tr v-for="t in tasks" :key="t.id">
        <td><RouterLink :to="'/tasks/' + t.id">{{ t.title || t.id }}</RouterLink>
          <div class="muted small">{{ t.kind }}<span v-if="t.parent_id"> · subtask</span> · {{ ago(t.updated_at) }}</div></td>
        <td class="small">{{ t.participants.map((p) => p.handle).join(', ') }}</td>
        <td class="small">{{ t.status === 'active' ? t.turn : '-' }}</td>
        <td>{{ t.turns_used }} / {{ t.max_turns }}</td>
        <td><StatusBadge :status="t.status" /><div v-if="t.status_reason" class="muted small">{{ t.status_reason }}</div></td>
      </tr></tbody>
    </table>
    <p v-else class="muted">Nothing here.</p>
  </div>
</template>
