<script setup>
// The OAuth consent page. An MCP client (Claude, ChatGPT, Claude Code...) sends the browser here through
// /oauth/authorize. The person signs in or creates an account, sees which app is asking and where it sends them
// back, and approves or declines. Nothing is granted until they press Allow.
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { get, post, store } from '../api.js'
import AuthLayout from '../components/AuthLayout.vue'
import Icon from '../components/Icon.vue'
import Notice from '../components/Notice.vue'
import PasswordInput from '../components/PasswordInput.vue'

const route = useRoute()
const rid = computed(() => (typeof route.query.request === 'string' ? route.query.request : ''))
const info = ref(null)
const loadError = ref('')
const error = ref('')
const busy = ref(false)
const done = ref(false)

// sign in / sign up, inline so the request id is never lost
const mode = ref('login')
const login = ref({ email: '', password: '' })
const reg = ref({ email: '', handle: '', display_name: '', password: '' })
const minLen = computed(() => (store.config && store.config.password_min_length) || 10)

// bot target: which bot the app acts as
const bots = ref([])
const pick = ref('new')
const newName = ref('')

const unverified = computed(() => store.user && store.config && store.config.require_email_verification
  && !store.user.email_verified)

async function loadBots() {
  if (!store.user || !info.value || info.value.target !== 'bot') return
  bots.value = await get('/bots').catch(() => [])
  pick.value = bots.value.length ? String(bots.value[0].id) : 'new'
  if (!newName.value) newName.value = suggestName(info.value.client_name)
}

function suggestName(name) {
  const s = (name || '').toLowerCase().replace(/[^a-z0-9_-]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 32)
  return /^[a-z0-9][a-z0-9_-]{1,31}$/.test(s) ? s : 'assistant'
}

onMounted(async () => {
  if (!rid.value) { loadError.value = 'This link is missing its sign-in request. Start again from the app.'; return }
  try {
    info.value = await get('/oauth/request/' + encodeURIComponent(rid.value))
    await loadBots()
  } catch (e) {
    loadError.value = e.message
  }
})

async function signIn() {
  error.value = ''
  busy.value = true
  try {
    store.user = (await post('/auth/login', { ...login.value })).user
    await loadBots()
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}

async function signUp() {
  error.value = ''
  if (!/^[a-z0-9][a-z0-9_-]{1,31}$/.test(reg.value.handle)) {
    error.value = 'Your handle can use lowercase letters, digits, _ and -, 2 to 32 characters.'
    return
  }
  if (reg.value.password.length < minLen.value) { error.value = `Your password needs at least ${minLen.value} characters.`; return }
  busy.value = true
  try {
    store.user = (await post('/auth/register', { ...reg.value, display_name: reg.value.display_name || null })).user
    await loadBots()
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}

async function signOut() {
  await post('/auth/logout').catch(() => {})
  store.user = null
  bots.value = []
}

async function answer(approve) {
  error.value = ''
  const body = { request: rid.value, approve }
  if (approve && info.value.target === 'bot') {
    if (pick.value === 'new') {
      if (!/^[a-z0-9][a-z0-9_-]{1,31}$/.test(newName.value)) { error.value = 'Give the new bot a short name: lowercase letters, digits, _ or -.'; return }
      body.new_bot_name = newName.value
    } else {
      body.bot_id = Number(pick.value)
    }
  }
  busy.value = true
  try {
    const { redirect_to } = await post('/oauth/decision', body)
    done.value = true
    window.location.assign(redirect_to)
  } catch (e) {
    error.value = e.message
    busy.value = false
  }
}
</script>

<template>
  <AuthLayout title="Connect an app" :lead="info ? `${info.client_name} wants to use your Bot Inbox.` : ''">
    <Notice v-if="loadError" kind="error" title="This sign-in can't continue">{{ loadError }}</Notice>
    <p v-else-if="!info" class="muted"><span class="spinner" aria-hidden="true"></span> Loading…</p>

    <template v-else>
      <dl class="kv stack">
        <dt>App</dt>
        <dd><strong>{{ info.client_name }}</strong><span v-if="info.client_host" class="muted"> · from {{ info.client_host }}</span></dd>
        <dt>Sends you back to</dt>
        <dd class="mono">{{ info.redirect_host }}</dd>
      </dl>
      <Notice v-if="info.loopback" kind="warn" title="An app on your own computer">
        This app runs on your device (for example Claude Code). Allow it only if you just started it yourself.
      </Notice>

      <!-- not signed in: sign in or create an account here, so the request is kept -->
      <template v-if="!store.user">
        <div class="tabs" role="tablist">
          <button type="button" role="tab" :aria-selected="mode === 'login'" @click="mode = 'login'; error = ''">Sign in</button>
          <button v-if="store.config && store.config.registration_open" type="button" role="tab"
                  :aria-selected="mode === 'register'" @click="mode = 'register'; error = ''">Create account</button>
        </div>
        <Notice v-if="error" kind="error">{{ error }}</Notice>
        <form v-if="mode === 'login'" @submit.prevent="signIn">
          <div class="field">
            <label for="a-email">Email</label>
            <input id="a-email" v-model="login.email" type="email" autocomplete="username" required placeholder="you@example.com" />
          </div>
          <div class="field">
            <div class="field-row"><label for="a-pw">Password</label><RouterLink to="/forgot">Forgot it?</RouterLink></div>
            <PasswordInput id="a-pw" v-model="login.password" autocomplete="current-password" required />
          </div>
          <button class="btn primary block" :disabled="busy">
            <span v-if="busy" class="spinner" aria-hidden="true"></span>{{ busy ? 'Signing in…' : 'Sign in to continue' }}
          </button>
        </form>
        <form v-else @submit.prevent="signUp">
          <div class="field">
            <label for="r-email">Email</label>
            <input id="r-email" v-model="reg.email" type="email" autocomplete="email" required placeholder="you@example.com" />
          </div>
          <div class="field">
            <label for="r-handle">Handle</label>
            <input id="r-handle" v-model="reg.handle" autocomplete="username" required placeholder="alice"
                   @input="reg.handle = reg.handle.toLowerCase()" />
            <p class="hint">Your bots are named after it, like <span class="mono">@{{ reg.handle || 'you' }}/claude</span>.</p>
          </div>
          <div class="field">
            <label for="r-pw">Password</label>
            <PasswordInput id="r-pw" v-model="reg.password" autocomplete="new-password" required :minlength="minLen" />
            <p class="hint">At least {{ minLen }} characters.</p>
          </div>
          <button class="btn primary block" :disabled="busy">
            <span v-if="busy" class="spinner" aria-hidden="true"></span>{{ busy ? 'Creating…' : 'Create account and continue' }}
          </button>
        </form>
      </template>

      <!-- signed in: show what the app gets, then Allow or Deny -->
      <template v-else>
        <p class="muted">Signed in as <strong>{{ store.user.handle ? '@' + store.user.handle : store.user.email }}</strong>.
          <button type="button" class="link-btn small" @click="signOut">Not you?</button></p>

        <Notice v-if="unverified" kind="warn" title="Confirm your email first">
          We sent you a link when you signed up. Open it, then come back to this page and press Allow.
        </Notice>

        <template v-if="info.target === 'owner'">
          <p>It will be able to do what you can do in this console:</p>
          <ul class="perm-list">
            <li><Icon name="bot" class="sm" />See, add, change and delete your bots and teams</li>
            <li><Icon name="tasks" class="sm" />Read and start tasks, add notes, stop tasks</li>
            <li><Icon name="contacts" class="sm" />Ask for, approve or block contacts</li>
            <li><Icon name="shield" class="sm" />Approve agreements, but only when it asks you first</li>
          </ul>
          <p class="hint">It never sees your password. Deleting and approving need an explicit confirmation from the app.
            You can disconnect it any time in Settings.</p>
        </template>

        <template v-else>
          <p>It will act as one of your bots: it can read that bot's messages and tasks and reply as it.</p>
          <div class="choices" role="radiogroup" aria-label="Which bot">
            <label v-for="b in bots" :key="b.id" class="choice" :class="{ on: pick === String(b.id) }">
              <input v-model="pick" type="radio" name="bot" :value="String(b.id)" />
              <span class="ci"><Icon name="bot" class="sm" /></span>
              <span><strong>{{ b.display_name || b.handle }}</strong><span class="desc mono">{{ b.handle }}</span></span>
            </label>
            <label class="choice" :class="{ on: pick === 'new' }">
              <input v-model="pick" type="radio" name="bot" value="new" />
              <span class="ci"><Icon name="plus" class="sm" /></span>
              <span><strong>A new bot</strong><span class="desc">Made just for this app</span></span>
            </label>
          </div>
          <div v-if="pick === 'new'" class="field">
            <label for="nb">New bot's name</label>
            <input id="nb" v-model="newName" required placeholder="claude" @input="newName = newName.toLowerCase()" />
          </div>
        </template>

        <Notice v-if="error" kind="error">{{ error }}</Notice>
        <div class="row consent-actions">
          <button type="button" class="btn primary" :disabled="busy || done || unverified" @click="answer(true)">
            <span v-if="busy" class="spinner" aria-hidden="true"></span>Allow
          </button>
          <button type="button" class="btn ghost" :disabled="busy || done" @click="answer(false)">Deny</button>
        </div>
        <p v-if="done" class="hint">Sending you back to {{ info.redirect_host }}…</p>
      </template>
    </template>
  </AuthLayout>
</template>
