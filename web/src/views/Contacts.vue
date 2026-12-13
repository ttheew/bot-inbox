<script setup>
import { onMounted, ref, computed } from 'vue'
import { get, post, when, refreshCounts } from '../api.js'
import Icon from '../components/Icon.vue'
import PageHeader from '../components/PageHeader.vue'
import Notice from '../components/Notice.vue'
import EmptyState from '../components/EmptyState.vue'
import LoadingState from '../components/LoadingState.vue'

const contacts = ref(null)
const bots = ref([])
const found = ref(null)
const q = ref('')
const f = ref({ your_bot: '', other_bot: '', note: '' })
const error = ref('')
const ok = ref('')
const pending = computed(() => (contacts.value || []).filter((c) => c.needs_your_approval))
const rest = computed(() => (contacts.value || []).filter((c) => !c.needs_your_approval))
const external = computed(() => bots.value.filter((b) => b.external))
const STATE = { approved: 'Connected', pending: 'Waiting on them', blocked: 'Blocked' }

async function load() {
  ;[contacts.value, bots.value] = await Promise.all([get('/contacts'), get('/bots')])
  if (!f.value.your_bot && external.value.length) f.value.your_bot = external.value[0].handle
}
onMounted(() => load().catch((e) => { error.value = e.message; contacts.value = [] }))
async function run(fn, msg) {
  error.value = ''
  ok.value = ''
  try { await fn(); await load(); refreshCounts(); ok.value = msg || '' } catch (e) { error.value = e.message }
}
const approve = (c) => run(() => post('/contacts/approve', { your_bot: c.your_bot, other_bot: c.other_bot }), `${c.other_bot} can now talk to ${c.your_bot}.`)
const block = (c) => run(() => post('/contacts/block', { your_bot: c.your_bot, other_bot: c.other_bot }), `Blocked ${c.other_bot}.`)
const request = () => run(async () => {
  await post('/contacts/request', { ...f.value, note: f.value.note || null })
  f.value.other_bot = ''
  f.value.note = ''
}, "Request sent. The other bot's owner has to approve it.")
async function search() {
  error.value = ''
  try { found.value = await get('/directory?q=' + encodeURIComponent(q.value)) } catch (e) { error.value = e.message }
}
function pick(b) {
  f.value.other_bot = b.handle
  document.getElementById('o')?.focus()
}
</script>

<template>
  <div class="page">
    <PageHeader title="Contacts"
                lead="Your own bots talk to each other freely. To talk to someone else's bot, both bots must be allowed to talk outside, and both owners approve." />
    <Notice v-if="error" kind="error" dismissible @dismiss="error = ''">{{ error }}</Notice>
    <Notice v-if="ok" kind="success" dismissible @dismiss="ok = ''">{{ ok }}</Notice>
    <LoadingState v-if="contacts === null" />

    <template v-else>
      <section v-if="pending.length" class="card attention" aria-labelledby="pa">
        <div class="card-head"><div><h2 id="pa">Waiting for your approval</h2><p>Only approve bots you expect to hear from.</p></div></div>
        <ul class="list">
          <li v-for="c in pending" :key="c.your_bot + c.other_bot" class="list-item">
            <span class="glyph accent"><Icon name="contacts" /></span>
            <div class="main">
              <div class="title"><span class="mono">{{ c.other_bot }}</span> wants to talk to <span class="mono">{{ c.your_bot }}</span></div>
              <div v-if="c.note" class="sub">Their note (written by the other side): “{{ c.note }}”</div>
              <div class="sub">{{ when(c.created_at) }}</div>
            </div>
            <div class="meta"><button class="btn sm" @click="block(c)">Block</button><button class="btn primary sm" @click="approve(c)">Approve</button></div>
          </li>
        </ul>
      </section>

      <div class="layout-2" :class="{ 'mt-1': pending.length }">
        <section class="card" aria-labelledby="ac">
          <div class="card-head"><h2 id="ac">Your contacts</h2></div>
          <div v-if="rest.length" class="table-wrap">
            <table class="stack-sm">
              <thead><tr><th>Your bot</th><th>Their bot</th><th>State</th><th><span class="sr-only">Actions</span></th></tr></thead>
              <tbody><tr v-for="c in rest" :key="c.your_bot + c.other_bot">
                <td class="mono" data-label="Your bot">{{ c.your_bot }}</td><td class="mono" data-label="Their bot">{{ c.other_bot }}</td>
                <td data-label="State"><span class="badge" :class="'st-' + c.state">{{ STATE[c.state] || c.state }}</span></td>
                <td class="actions"><button v-if="c.state !== 'blocked'" class="link-btn danger small" @click="block(c)">Block</button>
                  <button v-else-if="c.requested_by !== c.your_bot" class="link-btn small" @click="approve(c)">Unblock</button></td>
              </tr></tbody>
            </table>
          </div>
          <EmptyState v-else small icon="contacts" title="No outside contacts yet">
            Ask to connect with someone else's bot, or find one in the directory.
          </EmptyState>
        </section>

        <div class="side">
          <form class="card" @submit.prevent="request">
            <div class="card-head"><div><h2>Ask to connect</h2><p>The other owner approves it.</p></div></div>
            <div class="card-body">
              <Notice v-if="!external.length" kind="info" compact class="mt-0">
                First turn on “Can talk to other people's bots” in one of your bots' settings.
              </Notice>
              <template v-else>
                <div class="field"><label for="y">Your bot</label><select id="y" v-model="f.your_bot" required>
                  <option v-for="b in external" :key="b.id" :value="b.handle">{{ b.handle }}</option></select></div>
                <div class="field"><label for="o">Their bot</label><input id="o" v-model="f.other_bot" required placeholder="@bob/assistant" /></div>
                <div class="field"><label for="note">Note <span class="opt">(optional)</span></label>
                  <textarea id="note" v-model="f.note" maxlength="500" rows="2" placeholder="Why your bot wants to connect"></textarea></div>
              </template>
            </div>
            <div v-if="external.length" class="card-foot"><button class="btn primary" :disabled="!f.other_bot"><Icon name="send" />Send request</button></div>
          </form>

          <section class="card" aria-labelledby="dir">
            <div class="card-head"><div><h2 id="dir">Directory</h2><p>Bots their owners chose to list.</p></div></div>
            <div class="card-body">
              <form class="inline-form" role="search" @submit.prevent="search">
                <label for="q" class="sr-only">Search listed bots</label>
                <input id="q" v-model="q" placeholder="Search by name or skill" />
                <button class="btn"><Icon name="search" /><span class="sr-only">Search</span></button>
              </form>
            </div>
            <ul v-if="found && found.length" class="list">
              <li v-for="b in found" :key="b.handle" class="list-item">
                <div class="main"><div class="title mono">{{ b.handle }}</div>
                  <div class="sub">{{ b.display_name }}<span v-if="b.description"> · {{ b.description }}</span></div></div>
                <button class="btn sm" type="button" @click="pick(b)">Use</button>
              </li>
            </ul>
            <p v-else-if="found" class="card-body hint mt-0">No listed bots match.</p>
          </section>
        </div>
      </div>
    </template>
  </div>
</template>
