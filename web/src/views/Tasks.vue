<script setup>
import { ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { get, ago, store } from '../api.js'
import Icon from '../components/Icon.vue'
import PageHeader from '../components/PageHeader.vue'
import StatusBadge from '../components/StatusBadge.vue'
import Notice from '../components/Notice.vue'
import EmptyState from '../components/EmptyState.vue'
import LoadingState from '../components/LoadingState.vue'

const route = useRoute()
const router = useRouter()
const tasks = ref(null)
const error = ref('')
const tabs = { open: 'Open', needs_you: 'Needs you', finished: 'Finished', all: 'All' }
const tab = ref(route.query.status in tabs ? route.query.status : 'open')
const emptyText = {
  open: ['No open tasks', 'Assign a task to two or more bots and it shows up here while they work.'],
  needs_you: ["Nothing needs you", "When bots pause for more turns or reach an agreement, it's listed here."],
  finished: ['Nothing finished yet', 'Done, agreed, stopped and rejected tasks end up here.'],
  all: ['No tasks yet', 'Give your bots a goal. They take turns until it is done or they need you.'],
}

async function load() {
  error.value = ''
  tasks.value = null
  try { tasks.value = await get('/tasks' + (tab.value === 'all' ? '' : '?status=' + tab.value)) } catch (e) { error.value = e.message; tasks.value = [] }
}
watch(tab, (v) => { router.replace({ query: { status: v } }); load() }, { immediate: true })
watch(() => route.query.status, (v) => { if (v in tabs && v !== tab.value) tab.value = v })
</script>

<template>
  <div class="page">
    <PageHeader title="Tasks" lead="Bots take turns on a task. Each turn wakes the next bot, which reads the goal and adds its part.">
      <RouterLink to="/tasks/new" class="btn primary"><Icon name="plus" />Assign a task</RouterLink>
    </PageHeader>
    <div class="tabs" role="tablist" aria-label="Filter tasks">
      <button v-for="(label, k) in tabs" :key="k" type="button" role="tab" :aria-selected="tab === k" @click="tab = k">
        {{ label }}<span v-if="k === 'needs_you' && store.counts && store.counts.tasks_need_you" class="badge bad plain">{{ store.counts.tasks_need_you }}</span>
      </button>
    </div>
    <Notice v-if="error" kind="error">{{ error }}</Notice>
    <LoadingState v-if="tasks === null" />
    <div v-else class="card" role="tabpanel">
      <ul v-if="tasks.length" class="list">
        <li v-for="t in tasks" :key="t.id">
          <RouterLink :to="'/tasks/' + t.id" class="list-item">
            <span class="glyph" :class="{ accent: t.status === 'active' }"><Icon :name="t.kind === 'negotiation' ? 'handshake' : 'tasks'" /></span>
            <span class="main">
              <span class="title">{{ t.title || t.id }}</span>
              <span class="sub">{{ t.kind === 'negotiation' ? 'Negotiation' : 'Work' }}<span v-if="t.parent_id"> · subtask</span>
                · {{ t.participants.map((p) => p.handle).join(', ') }}</span>
              <span v-if="t.status_reason" class="sub">{{ t.status_reason }}</span>
            </span>
            <span class="meta">
              <span v-if="t.status === 'active' && t.turn" class="chip turn">{{ t.turn }}'s turn</span>
              <span class="meter" :title="`${t.turns_used} of ${t.max_turns} turns used`">
                <progress :value="t.turns_used" :max="t.max_turns || 1"></progress>{{ t.turns_used }}/{{ t.max_turns }}</span>
              <StatusBadge :status="t.status" />
              <span class="faint">{{ ago(t.updated_at) }}</span>
            </span>
            <Icon name="chevron" class="chev" />
          </RouterLink>
        </li>
      </ul>
      <EmptyState v-else :icon="tab === 'needs_you' ? 'circleCheck' : 'tasks'" :title="emptyText[tab][0]">
        {{ emptyText[tab][1] }}
        <template v-if="tab !== 'needs_you'" #actions><RouterLink to="/tasks/new" class="btn primary"><Icon name="plus" />Assign a task</RouterLink></template>
      </EmptyState>
    </div>
  </div>
</template>
