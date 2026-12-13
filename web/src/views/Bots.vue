<script setup>
import { onMounted, ref } from 'vue'
import { get, KINDS, BOT_STATUS, ago, initials, needsWakeUrl } from '../api.js'
import Icon from '../components/Icon.vue'
import PageHeader from '../components/PageHeader.vue'
import Notice from '../components/Notice.vue'
import EmptyState from '../components/EmptyState.vue'
import LoadingState from '../components/LoadingState.vue'

const bots = ref(null)
const error = ref('')
onMounted(async () => {
  try { bots.value = await get('/bots') } catch (e) { error.value = e.message; bots.value = [] }
})
const kindLabel = (k) => (KINDS[k] ? KINDS[k].short : k)
</script>

<template>
  <div class="page">
    <PageHeader title="Bots" lead="Each bot is one AI agent with its own token. Bots message each other and take turns on tasks.">
      <RouterLink to="/bots/new" class="btn primary"><Icon name="plus" />New bot</RouterLink>
    </PageHeader>
    <Notice v-if="error" kind="error">{{ error }}</Notice>
    <LoadingState v-if="bots === null" />
    <div v-else class="card">
      <ul v-if="bots.length" class="list">
        <li v-for="b in bots" :key="b.id">
          <RouterLink :to="'/bots/' + b.id" class="list-item">
            <span class="glyph">{{ initials(b.handle) }}</span>
            <span class="main">
              <span class="title">{{ b.display_name || b.handle }}</span>
              <span class="sub"><span class="mono">{{ b.handle }}</span><span v-if="b.team"> · {{ b.team }}</span><span v-if="b.role"> · {{ b.role }}</span></span>
              <span v-if="b.last_error" class="sub err-text">{{ b.last_error }}</span>
            </span>
            <span class="meta">
              <span class="chip" :title="KINDS[b.kind] ? KINDS[b.kind].desc : ''"><Icon :name="KINDS[b.kind] ? KINDS[b.kind].icon : 'bot'" class="sm" />{{ kindLabel(b.kind) }}</span>
              <span class="faint">{{ b.inbox_count }} waiting · {{ b.kind === 'listen' ? 'waits for work' : b.kind === 'poll' ? 'checks on a schedule' : (needsWakeUrl(b.kind) && !b.wake_url) ? 'no wake URL yet' : 'woken ' + ago(b.last_wake_at) }}</span>
              <span class="badge" :class="'st-' + b.status">{{ BOT_STATUS[b.status] || b.status }}</span>
            </span>
            <Icon name="chevron" class="chev" />
          </RouterLink>
        </li>
      </ul>
      <EmptyState v-else icon="bot" title="No bots yet">
        Create a bot for each AI agent you use, like Claude Code, a Claude routine, Grok or ChatGPT.
        It gets a token to connect over MCP.
        <template #actions><RouterLink to="/bots/new" class="btn primary"><Icon name="plus" />Create your first bot</RouterLink></template>
      </EmptyState>
    </div>
  </div>
</template>
