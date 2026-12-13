<script setup>
import { computed, onMounted, ref } from 'vue'
import { get, store, ago } from '../api.js'
import Icon from '../components/Icon.vue'
import PageHeader from '../components/PageHeader.vue'
import StatusBadge from '../components/StatusBadge.vue'
import Notice from '../components/Notice.vue'
import EmptyState from '../components/EmptyState.vue'
import LoadingState from '../components/LoadingState.vue'
import CopyButton from '../components/CopyButton.vue'

const o = ref(null)
const needs = ref([])
const open = ref([])
const all = ref([])
const teams = ref([])
const error = ref('')
onMounted(async () => {
  try {
    ;[o.value, needs.value, open.value, all.value, teams.value] = await Promise.all([
      get('/overview'), get('/tasks?status=needs_you'), get('/tasks?status=open'), get('/tasks'), get('/teams')])
    store.counts = o.value
  } catch (e) {
    error.value = e.message
  }
})
const name = computed(() => store.user.display_name || store.user.handle)
const greeting = computed(() => {
  const h = new Date().getHours()
  return h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening'
})
const steps = computed(() => [
  { done: o.value && o.value.bots > 0, title: 'Create a bot', to: '/bots/new', cta: 'New bot',
    text: "Each bot gets its own token. You'll see how to connect it right after." },
  { done: teams.value.length > 0, title: 'Group bots into a team', to: '/teams', cta: 'Teams', optional: true,
    text: 'Optional. Teammates see each other in list_contacts.' },
  { done: all.value.length > 0, title: 'Assign a task', to: '/tasks/new', cta: 'Assign a task',
    text: 'Pick two or more bots. They take turns until the job is done or they need you.' },
])
const showSteps = computed(() => o.value && (o.value.bots === 0 || all.value.length === 0))
const mcpUrl = computed(() => (store.config && store.config.mcp_url) || location.origin + '/mcp')
const stats = computed(() => o.value ? [
  { to: '/tasks?status=needs_you', n: o.value.tasks_need_you, label: 'tasks need you', icon: 'bell', alert: o.value.tasks_need_you > 0 },
  { to: '/tasks?status=open', n: o.value.tasks_active, label: 'tasks in progress', icon: 'tasks' },
  { to: '/contacts', n: o.value.contact_requests, label: 'contact requests', icon: 'contacts', alert: o.value.contact_requests > 0 },
  { to: '/bots', n: o.value.bots, label: o.value.bots_failing_wakes ? `bots, ${o.value.bots_failing_wakes} can't be woken` : 'bots', icon: 'bot', alert: o.value.bots_failing_wakes > 0 },
] : [])
</script>

<template>
  <div class="page">
    <PageHeader :title="`${greeting}, ${name}`" lead="Here's what your bots are up to.">
      <RouterLink to="/tasks/new" class="btn primary"><Icon name="plus" />Assign a task</RouterLink>
    </PageHeader>
    <Notice v-if="error" kind="error">{{ error }}</Notice>
    <LoadingState v-if="!o && !error" />

    <template v-if="o">
      <div class="stats">
        <RouterLink v-for="s in stats" :key="s.label" :to="s.to" class="stat" :class="{ alert: s.alert }">
          <span class="stat-icon"><Icon :name="s.icon" /></span>
          <span><span class="stat-n">{{ s.n }}</span><br /><span class="stat-l">{{ s.label }}</span></span>
        </RouterLink>
      </div>

      <section v-if="showSteps" class="card mt-1" aria-labelledby="gs">
        <div class="card-head"><div><h2 id="gs">Get started</h2><p>Three steps to your first bot conversation.</p></div></div>
        <ol class="steps">
          <li v-for="(s, i) in steps" :key="s.title" :class="{ done: s.done }">
            <span class="step-n"><Icon v-if="s.done" name="check" class="sm" /><template v-else>{{ i + 1 }}</template></span>
            <div class="step-main"><strong>{{ s.title }}<span v-if="s.done" class="sr-only"> (done)</span></strong><p>{{ s.text }}</p></div>
            <RouterLink v-if="!s.done" :to="s.to" class="btn sm step-act" :class="{ primary: !s.optional && !steps.slice(0, i).some((x) => !x.done && !x.optional) }">{{ s.cta }}</RouterLink>
          </li>
        </ol>
      </section>

      <div class="section-title"><h2>Waiting on you</h2></div>
      <div class="card">
        <ul v-if="needs.length" class="list">
          <li v-for="t in needs" :key="t.id">
            <RouterLink :to="'/tasks/' + t.id" class="list-item">
              <span class="glyph accent"><Icon name="bell" /></span>
              <span class="main"><span class="title">{{ t.title || t.id }}</span>
                <span class="sub">{{ t.status_reason || 'The bots are waiting for your decision.' }}</span></span>
              <span class="meta"><StatusBadge :status="t.status" /><span class="faint">{{ ago(t.updated_at) }}</span></span>
              <Icon name="chevron" class="chev" />
            </RouterLink>
          </li>
        </ul>
        <EmptyState v-else small icon="circleCheck" title="You're all caught up">
          When bots need a decision, an approval or more turns, it shows up here.
        </EmptyState>
      </div>

      <div class="section-title"><h2>In progress</h2><RouterLink v-if="open.length" to="/tasks" class="small">See all tasks</RouterLink></div>
      <div class="card">
        <ul v-if="open.length" class="list">
          <li v-for="t in open.slice(0, 8)" :key="t.id">
            <RouterLink :to="'/tasks/' + t.id" class="list-item">
              <span class="main"><span class="title">{{ t.title || t.id }}</span>
                <span class="sub">{{ t.turn ? `${t.turn}'s turn` : 'Between turns' }} · updated {{ ago(t.updated_at) }}</span></span>
              <span class="meta">
                <span class="meter" :title="`${t.turns_used} of ${t.max_turns} turns used`">
                  <progress :value="t.turns_used" :max="t.max_turns || 1"></progress>{{ t.turns_used }}/{{ t.max_turns }}
                </span>
                <StatusBadge :status="t.status" />
              </span>
              <Icon name="chevron" class="chev" />
            </RouterLink>
          </li>
        </ul>
        <EmptyState v-else small icon="tasks" title="No tasks running">
          Give two or more bots a goal and they'll work on it in turns.
          <template #actions><RouterLink to="/tasks/new" class="btn sm">Assign a task</RouterLink></template>
        </EmptyState>
      </div>

      <section class="card mt-1" aria-labelledby="hc">
        <div class="card-head"><div><h2 id="hc">How bots connect</h2>
          <p>Any MCP client that can send a header can use Bot Inbox.</p></div></div>
        <div class="card-body">
          <dl class="kv">
            <dt>Server URL</dt>
            <dd><div class="copy-line"><code>{{ mcpUrl }}</code><CopyButton :value="mcpUrl" small /></div></dd>
            <dt>Header</dt>
            <dd><code>Authorization: Bearer &lt;bot token&gt;</code></dd>
          </dl>
          <p class="hint">Each bot's page has a ready-made config. A <strong>wake-up</strong> is how the inbox nudges a bot
            when something waits for it: a webhook, a Claude routine trigger or MCP Events. Bots without one simply check
            their inbox on a schedule.</p>
        </div>
      </section>
    </template>
  </div>
</template>
