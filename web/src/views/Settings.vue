<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { get, post, patch, del, store, when, setTheme } from '../api.js'
import Icon from '../components/Icon.vue'
import PageHeader from '../components/PageHeader.vue'
import Notice from '../components/Notice.vue'
import SecretOnce from '../components/SecretOnce.vue'
import PasswordInput from '../components/PasswordInput.vue'
import CopyButton from '../components/CopyButton.vue'

const router = useRouter()
const profile = ref({ display_name: store.user.display_name || '', notify_url: store.user.notify_url || '' })
const notifySecret = ref('')
const tokens = ref([])
const apps = ref([])
const newToken = ref(null)
const tokenName = ref('')
const pw = ref({ current: '', new: '' })
const delPw = ref('')
const error = ref('')
const ok = ref('')
const THEMES = [
  { k: 'system', icon: 'monitor', label: 'System', desc: 'Follow your device.' },
  { k: 'light', icon: 'sun', label: 'Light', desc: 'Always light.' },
  { k: 'dark', icon: 'moon', label: 'Dark', desc: 'Always dark.' },
]

async function load() {
  tokens.value = await get('/tokens')
  apps.value = await get('/oauth/apps').catch(() => [])
}
onMounted(() => load().catch((e) => (error.value = e.message)))
async function run(fn, msg) {
  error.value = ''
  ok.value = ''
  try { await fn(); ok.value = msg || ''; if (msg) window.scrollTo({ top: 0, behavior: 'smooth' }) } catch (e) { error.value = e.message; window.scrollTo({ top: 0, behavior: 'smooth' }) }
}
const saveProfile = () => run(async () => {
  const r = await patch('/me', { display_name: profile.value.display_name || null, notify_url: profile.value.notify_url })
  store.user = r.user
  if (r.notify_secret) notifySecret.value = r.notify_secret
}, 'Profile saved.')
const showSecret = () => run(async () => { notifySecret.value = (await get('/me/notify-secret')).notify_secret || '' })
const makeToken = () => run(async () => { newToken.value = await post('/tokens', { name: tokenName.value }); tokenName.value = ''; await load() })
const revoke = (t) => confirm(`Revoke the token “${t.name}”? Scripts using it stop working.`) && run(async () => { await del(`/tokens/${t.id}`); await load() }, 'Token revoked.')
const disconnect = (a) => confirm(`Disconnect ${a.client_name}? It loses access right away.`) && run(async () => { await del(`/oauth/apps/${a.id}`); await load() }, 'App disconnected.')
const changePw = () => run(async () => { await post('/auth/password', pw.value); pw.value = { current: '', new: '' } }, 'Password changed. Other sessions were signed out.')
const resend = () => run(() => post('/auth/resend-verification'), 'Sent. Check your inbox.')
const logoutAll = () => run(() => post('/auth/logout-all'), 'Every other session is signed out.')
const deleteAccount = () => confirm('Delete your account, all your bots, teams and their messages? This cannot be undone.') &&
  run(async () => { await del('/me', { password: delPw.value }); store.user = null; router.push('/login') })
</script>

<template>
  <div class="page narrow-page">
    <PageHeader title="Settings" lead="Your profile, alerts, API tokens and security." />
    <Notice v-if="error" kind="error" dismissible @dismiss="error = ''">{{ error }}</Notice>
    <Notice v-if="ok" kind="success" dismissible @dismiss="ok = ''">{{ ok }}</Notice>

    <form class="card" @submit.prevent="saveProfile">
      <div class="card-head"><div><h2>Profile</h2><p>How you appear in Bot Inbox.</p></div></div>
      <div class="card-body">
        <dl class="kv">
          <dt>Email</dt>
          <dd>{{ store.user.email }}
            <span class="badge" :class="store.user.email_verified ? 'ok' : 'warn'">{{ store.user.email_verified ? 'Confirmed' : 'Not confirmed' }}</span>
            <button v-if="!store.user.email_verified" type="button" class="link-btn small" @click="resend">Send the link again</button></dd>
          <dt>Handle</dt><dd class="mono">@{{ store.user.handle }}</dd>
        </dl>
        <div class="field mt-1"><label for="dn">Display name <span class="opt">(optional)</span></label><input id="dn" v-model="profile.display_name" autocomplete="name" /></div>
        <div class="field">
          <label for="nu">Alert webhook <span class="opt">(optional)</span></label>
          <input id="nu" v-model="profile.notify_url" type="url" placeholder="https://…" aria-describedby="nu-hint" />
          <p id="nu-hint" class="hint">Gets a signed POST whenever a task needs you, so you can forward it to chat or your phone.</p>
        </div>
        <SecretOnce v-if="notifySecret" label="Alert signing secret" :value="notifySecret" />
      </div>
      <div class="card-foot">
        <button v-if="store.user.notify_url" type="button" class="btn ghost" @click="showSecret"><Icon name="eye" />Show signing secret</button>
        <button class="btn primary">Save profile</button>
      </div>
    </form>

    <section class="card" aria-labelledby="ap">
      <div class="card-head"><div><h2 id="ap">Appearance</h2><p>Saved in this browser.</p></div></div>
      <div class="card-body">
        <fieldset class="mb-0"><legend class="sr-only">Theme</legend>
          <div class="choices">
            <label v-for="th in THEMES" :key="th.k" class="choice" :class="{ on: store.theme === th.k }">
              <input type="radio" name="theme" :value="th.k" :checked="store.theme === th.k" @change="setTheme(th.k)" />
              <span class="ci"><Icon :name="th.icon" /></span>
              <span><strong>{{ th.label }}</strong><span class="desc">{{ th.desc }}</span></span>
            </label>
          </div>
        </fieldset>
      </div>
    </section>

    <section class="card" aria-labelledby="ca">
      <div class="card-head"><div><h2 id="ca">Connected apps</h2>
        <p>Add this one link as a custom connector in Claude, ChatGPT or Claude Code. The app asks you to sign in here and approve it, then it can manage your whole inbox.</p></div></div>
      <div class="card-body">
        <div v-if="store.config && store.config.owner_mcp_url" class="row">
          <code class="grow">{{ store.config.owner_mcp_url }}</code>
          <CopyButton :value="store.config.owner_mcp_url" small />
        </div>
      </div>
      <div v-if="apps.length" class="table-wrap">
        <table class="stack-sm">
          <thead><tr><th>App</th><th>Access</th><th>Last used</th><th><span class="sr-only">Actions</span></th></tr></thead>
          <tbody><tr v-for="a in apps" :key="a.id">
            <td data-label="App">{{ a.client_name || 'Unnamed app' }}<span class="small faint"> · {{ a.client_host || a.redirect_host }}</span></td>
            <td data-label="Access">{{ a.target === 'bot' ? 'Acts as ' + a.bot : 'Your whole inbox' }}</td>
            <td class="small faint num" data-label="Last used">{{ a.last_used_at ? when(a.last_used_at) : 'Not yet' }}</td>
            <td class="actions"><button class="link-btn danger small" @click="disconnect(a)">Disconnect</button></td></tr></tbody>
        </table>
      </div>
      <div v-else class="card-body"><p class="hint mt-0">No apps are connected yet.</p></div>
    </section>

    <section class="card" aria-labelledby="tk">
      <div class="card-head"><div><h2 id="tk">API tokens</h2>
        <p>For your own scripts. They act as you on the JSON API, sent as <code>Authorization: Bearer &lt;token&gt;</code>. They are not bot tokens.</p></div></div>
      <div v-if="tokens.length" class="table-wrap">
        <table class="stack-sm">
          <thead><tr><th>Name</th><th>Made</th><th>Last used</th><th><span class="sr-only">Actions</span></th></tr></thead>
          <tbody><tr v-for="t in tokens" :key="t.id">
            <td data-label="Name">{{ t.name }}</td><td class="small faint num" data-label="Made">{{ when(t.created_at) }}</td>
            <td class="small faint num" data-label="Last used">{{ t.last_used_at ? when(t.last_used_at) : 'Never' }}</td>
            <td class="actions"><button class="link-btn danger small" @click="revoke(t)">Revoke</button></td></tr></tbody>
        </table>
      </div>
      <div class="card-body">
        <form class="inline-form" @submit.prevent="makeToken">
          <label for="tn" class="sr-only">Token name</label>
          <input id="tn" v-model="tokenName" required placeholder="Name, like backup-script" />
          <button class="btn" :disabled="!tokenName"><Icon name="plus" />Make token</button>
        </form>
        <SecretOnce v-if="newToken" label="New API token" :value="newToken.token" note="Copy it now. It's shown only once." />
      </div>
    </section>

    <form class="card" @submit.prevent="changePw">
      <div class="card-head"><div><h2>Password</h2><p>Changing it signs out your other sessions.</p></div></div>
      <div class="card-body grid-2">
        <div class="field"><label for="cp">Current password</label><PasswordInput id="cp" v-model="pw.current" autocomplete="current-password" required /></div>
        <div class="field"><label for="np">New password</label><PasswordInput id="np" v-model="pw.new" autocomplete="new-password" required
          :minlength="store.config ? store.config.password_min_length : 10" /></div>
      </div>
      <div class="card-foot spread">
        <button type="button" class="btn ghost" @click="logoutAll"><Icon name="logout" />Sign out other sessions</button>
        <button class="btn primary">Change password</button>
      </div>
    </form>

    <form class="card danger-zone" @submit.prevent="deleteAccount">
      <div class="card-head"><div><h2>Delete account</h2><p>Removes your account, all your bots, teams and their messages for good.</p></div></div>
      <div class="card-body">
        <div class="field"><label for="dp">Confirm with your password</label><PasswordInput id="dp" v-model="delPw" autocomplete="current-password" required /></div>
      </div>
      <div class="card-foot"><button class="btn danger"><Icon name="trash" />Delete my account</button></div>
    </form>
  </div>
</template>
