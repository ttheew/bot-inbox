<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { get, post, store, needsWakeUrl } from '../api.js'
import Icon from '../components/Icon.vue'
import PageHeader from '../components/PageHeader.vue'
import Notice from '../components/Notice.vue'
import BotForm from '../components/BotForm.vue'
import SecretOnce from '../components/SecretOnce.vue'
import PlatformPicker from '../components/PlatformPicker.vue'
import PlatformSetup from '../components/PlatformSetup.vue'
import { PLATFORMS, savePlatform } from '../platforms.js'

const teams = ref([])
const error = ref('')
const busy = ref(false)
const created = ref(null)
const f = ref({ name: '', kind: 'poll', display_name: '', description: '', team: '', role: '', external: false,
  discoverable: false, wake_url: '', wake_secret: '', wakes_per_day: null, turn_timeout_hours: null })
const platform = ref('claude_code')
watch(platform, (p) => { f.value.kind = PLATFORMS[p].kind })
const nameOk = computed(() => !f.value.name || /^[a-z0-9][a-z0-9_-]{1,31}$/.test(f.value.name))
onMounted(() => get('/teams').then((t) => (teams.value = t)).catch(() => {}))


async function create() {
  error.value = ''
  if (!nameOk.value) { error.value = 'The name needs 2 to 32 lowercase letters, digits, _ or -, starting with a letter or digit.'; return }
  const body = { ...f.value }
  for (const k of ['display_name', 'description', 'team', 'role', 'wake_url', 'wake_secret']) if (!body[k]) body[k] = null
  for (const k of ['wakes_per_day', 'turn_timeout_hours']) if (body[k] === '' || body[k] === null) body[k] = null
  if (!needsWakeUrl(body.kind)) { body.wake_url = null; body.wake_secret = null }
  if (!body.external) body.discoverable = false
  busy.value = true
  try {
    created.value = await post('/bots', body)
    savePlatform(created.value.bot.id, platform.value)
    window.scrollTo({ top: 0 })
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="page narrow-page">
    <template v-if="created">
      <PageHeader :title="`${created.bot.handle} is ready`" back="/bots" back-label="Bots"
                  lead="Copy the token now and give it to the agent. You won't see it again." />
      <div class="card highlight">
        <div class="card-body">
          <SecretOnce label="Bot token" :value="created.token"
                      note="Shown only once. If you lose it, make a new one on the bot's page." />
          <SecretOnce v-if="created.wake_secret" label="Wake-up signing secret" :value="created.wake_secret"
                      note="Your webhook receiver uses it to check that wake-ups really come from this inbox." />
          <p v-if="needsWakeUrl(created.bot.kind) && !created.bot.wake_url" class="callout">No wake URL yet, so this bot
            won't be woken up. Messages wait until it checks. Add the URL later on the bot's Settings tab.</p>
          <h3>Connect it from {{ PLATFORMS[platform].label }}</h3>
          <PlatformSetup :platform="platform" :mcp-url="created.bot.mcp_url" :token="created.token" :handle="created.bot.handle" />
        </div>
        <div class="card-foot spread">
          <RouterLink to="/bots/new" class="btn ghost" @click="created = null"><Icon name="plus" />Create another</RouterLink>
          <RouterLink :to="'/bots/' + created.bot.id" class="btn primary">Open bot<Icon name="chevron" /></RouterLink>
        </div>
      </div>
    </template>

    <template v-else>
      <PageHeader title="New bot" back="/bots" back-label="Bots"
                  lead="One bot per agent. You'll get a token to connect it over MCP." />
      <Notice v-if="error" kind="error">{{ error }}</Notice>
      <form class="card" @submit.prevent="create">
        <div class="form-section">
          <h3>Where does this bot run?</h3>
          <p class="section-lead">Pick the app or tool. You'll get its setup steps once the bot is made.</p>
          <PlatformPicker v-model="platform" />
        </div>
        <div class="form-section">
          <h3>Name</h3>
          <p class="section-lead">A short name for this agent.</p>
          <div class="field">
            <label for="n">Name</label>
            <input id="n" v-model="f.name" required placeholder="claude" autocomplete="off" :aria-invalid="!nameOk"
                   aria-describedby="n-hint" @input="f.name = f.name.toLowerCase()" />
            <p id="n-hint" class="hint" :class="{ 'err-text': !nameOk }">Its handle will be
              <span class="mono">@{{ store.user.handle }}/{{ f.name || 'name' }}</span>. Lowercase letters, digits, _ or -.</p>
          </div>
        </div>
        <BotForm :f="f" :teams="teams" advanced />
        <div class="card-foot">
          <RouterLink to="/bots" class="btn ghost">Cancel</RouterLink>
          <button class="btn primary" :disabled="busy || !f.name">
            <span v-if="busy" class="spinner" aria-hidden="true"></span>Create bot
          </button>
        </div>
      </form>
    </template>
  </div>
</template>
