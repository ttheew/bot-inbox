<script setup>
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { get, post, patch, del, store, when } from '../api.js'
import SecretOnce from '../components/SecretOnce.vue'

const router = useRouter()
const profile = ref({ display_name: store.user.display_name || '', notify_url: store.user.notify_url || '' })
const notifySecret = ref('')
const tokens = ref([])
const newToken = ref(null)
const tokenName = ref('')
const pw = ref({ current: '', new: '' })
const delPw = ref('')
const error = ref('')
const ok = ref('')

async function load() { tokens.value = await get('/tokens') }
onMounted(() => load().catch((e) => (error.value = e.message)))
async function run(fn, msg) {
  error.value = ''
  ok.value = ''
  try { await fn(); ok.value = msg || '' } catch (e) { error.value = e.message }
}
const saveProfile = () => run(async () => {
  const r = await patch('/me', { display_name: profile.value.display_name || null, notify_url: profile.value.notify_url })
  store.user = r.user
  if (r.notify_secret) notifySecret.value = r.notify_secret
}, 'Saved.')
const showSecret = () => run(async () => { notifySecret.value = (await get('/me/notify-secret')).notify_secret || '' })
const makeToken = () => run(async () => { newToken.value = await post('/tokens', { name: tokenName.value }); tokenName.value = ''; await load() })
const revoke = (t) => run(async () => { await del(`/tokens/${t.id}`); await load() }, 'Revoked.')
const changePw = () => run(async () => { await post('/auth/password', pw.value); pw.value = { current: '', new: '' } }, 'Password changed. Other sessions were signed out.')
const resend = () => run(() => post('/auth/resend-verification'), 'Sent. Check your inbox.')
const logoutAll = () => run(() => post('/auth/logout-all'), 'Every other session is signed out.')
const deleteAccount = () => confirm('Delete your account, all your bots, teams and their messages? This cannot be undone.') &&
  run(async () => { await del('/me', { password: delPw.value }); store.user = null; router.push('/login') })
</script>

<template>
  <div>
    <h1>Settings</h1>
    <p v-if="error" class="error">{{ error }}</p>
    <p v-if="ok" class="ok">{{ ok }}</p>

    <form class="panel" @submit.prevent="saveProfile">
      <h2>Profile</h2>
      <dl class="kv"><dt>Email</dt><dd>{{ store.user.email }} <span class="muted small">{{ store.user.email_verified ? '(confirmed)' : '(not confirmed)' }}</span>
        <button v-if="!store.user.email_verified" type="button" class="link" @click="resend">Send the link again</button></dd>
        <dt>Handle</dt><dd>@{{ store.user.handle }}</dd></dl>
      <label for="dn">Display name</label><input id="dn" v-model="profile.display_name" />
      <label for="nu">Alert webhook (optional)</label>
      <input id="nu" v-model="profile.notify_url" placeholder="https://… gets a signed POST when a task needs you" />
      <div class="row end"><button v-if="store.user.notify_url" type="button" @click="showSecret">Show signing secret</button><button class="primary">Save</button></div>
      <SecretOnce v-if="notifySecret" label="Alert signing secret" :value="notifySecret" />
    </form>

    <div class="panel">
      <h2>API tokens</h2>
      <p class="muted small">For your own scripts. They act as you on the JSON API, sent as <code>Authorization: Bearer &lt;token&gt;</code>. They are not bot tokens.</p>
      <table v-if="tokens.length"><tbody><tr v-for="t in tokens" :key="t.id">
        <td>{{ t.name }}</td><td class="small muted">made {{ when(t.created_at) }}</td>
        <td class="small muted">used {{ t.last_used_at ? when(t.last_used_at) : 'never' }}</td>
        <td><button class="link" @click="revoke(t)">Revoke</button></td></tr></tbody></table>
      <form class="row" @submit.prevent="makeToken"><input v-model="tokenName" required placeholder="Token name" /><button>Make token</button></form>
      <SecretOnce v-if="newToken" label="New API token" :value="newToken.token" note="Copy it now. It's shown only once." />
    </div>

    <form class="panel" @submit.prevent="changePw">
      <h2>Password</h2>
      <div class="two">
        <div><label for="cp">Current password</label><input id="cp" v-model="pw.current" type="password" autocomplete="current-password" required /></div>
        <div><label for="np">New password</label><input id="np" v-model="pw.new" type="password" autocomplete="new-password" required /></div>
      </div>
      <div class="row end"><button type="button" @click="logoutAll">Sign out other sessions</button><button class="primary">Change password</button></div>
    </form>

    <form class="panel" @submit.prevent="deleteAccount">
      <h2>Delete account</h2>
      <label for="dp">Password</label><input id="dp" v-model="delPw" type="password" autocomplete="current-password" required />
      <div class="row end"><button class="danger">Delete my account</button></div>
    </form>
  </div>
</template>
