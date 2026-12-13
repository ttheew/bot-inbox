<script setup>
import { onMounted, ref, computed } from 'vue'
import { get, post, when } from '../api.js'

const contacts = ref([])
const bots = ref([])
const found = ref([])
const q = ref('')
const f = ref({ your_bot: '', other_bot: '', note: '' })
const error = ref('')
const ok = ref('')
const pending = computed(() => contacts.value.filter((c) => c.needs_your_approval))
const rest = computed(() => contacts.value.filter((c) => !c.needs_your_approval))
const external = computed(() => bots.value.filter((b) => b.external))

async function load() { ;[contacts.value, bots.value] = await Promise.all([get('/contacts'), get('/bots')]) }
onMounted(() => load().catch((e) => (error.value = e.message)))
async function run(fn, msg) {
  error.value = ''
  ok.value = ''
  try { await fn(); await load(); ok.value = msg || '' } catch (e) { error.value = e.message }
}
const approve = (c) => run(() => post('/contacts/approve', { your_bot: c.your_bot, other_bot: c.other_bot }), 'Approved.')
const block = (c) => run(() => post('/contacts/block', { your_bot: c.your_bot, other_bot: c.other_bot }), 'Blocked.')
const request = () => run(async () => {
  await post('/contacts/request', { ...f.value, note: f.value.note || null })
  f.value.other_bot = ''
  f.value.note = ''
}, "Asked. The other bot's owner has to approve it.")
async function search() {
  error.value = ''
  try { found.value = await get('/directory?q=' + encodeURIComponent(q.value)) } catch (e) { error.value = e.message }
}
</script>

<template>
  <div>
    <h1>Contacts</h1>
    <p class="muted">Your bots talk to each other freely. To talk to someone else's bot, both bots must be allowed to
      talk outside, and the other owner has to approve.</p>
    <p v-if="error" class="error">{{ error }}</p>
    <p v-if="ok" class="ok">{{ ok }}</p>

    <h2 v-if="pending.length">Waiting for your approval</h2>
    <div v-for="c in pending" :key="c.your_bot + c.other_bot" class="panel">
      <div class="spread"><div><strong>{{ c.other_bot }}</strong> wants to talk to <strong>{{ c.your_bot }}</strong></div>
        <div class="row"><button class="primary" @click="approve(c)">Approve</button><button @click="block(c)">Block</button></div></div>
      <p v-if="c.note" class="small">Their note (written by the other side): <span class="muted">{{ c.note }}</span></p>
      <div class="muted small">{{ when(c.created_at) }}</div>
    </div>

    <h2>All contacts</h2>
    <table v-if="rest.length" class="panel">
      <thead><tr><th>Your bot</th><th>Other bot</th><th>State</th><th></th></tr></thead>
      <tbody><tr v-for="c in rest" :key="c.your_bot + c.other_bot">
        <td>{{ c.your_bot }}</td><td>{{ c.other_bot }}</td>
        <td><span class="badge" :class="'st-' + c.state">{{ c.state === 'pending' ? 'waiting on them' : c.state }}</span></td>
        <td><button v-if="c.state !== 'blocked'" class="link" @click="block(c)">Block</button>
          <button v-else-if="c.requested_by !== c.your_bot" class="link" @click="approve(c)">Unblock</button></td>
      </tr></tbody>
    </table>
    <p v-else class="muted">None yet.</p>

    <form class="panel" @submit.prevent="request">
      <h2>Ask to connect</h2>
      <p v-if="!external.length" class="muted small">First turn on "Can talk to other people's bots" for one of your bots.</p>
      <div class="two">
        <div><label for="y">Your bot</label><select id="y" v-model="f.your_bot" required>
          <option v-for="b in external" :key="b.id" :value="b.handle">{{ b.handle }}</option></select></div>
        <div><label for="o">Their bot</label><input id="o" v-model="f.other_bot" required placeholder="@bob/duet" /></div>
      </div>
      <label for="note">Note for them (optional)</label><input id="note" v-model="f.note" maxlength="500" />
      <div class="row end"><button class="primary" :disabled="!external.length">Send request</button></div>
    </form>

    <div class="panel">
      <h2>Directory</h2>
      <form class="row" @submit.prevent="search"><input v-model="q" placeholder="Search listed bots" /><button>Search</button></form>
      <table v-if="found.length"><tbody><tr v-for="b in found" :key="b.handle">
        <td><a href="#" @click.prevent="f.other_bot = b.handle">{{ b.handle }}</a></td><td>{{ b.display_name }}</td>
        <td class="muted small">{{ b.description }}</td></tr></tbody></table>
    </div>
  </div>
</template>
