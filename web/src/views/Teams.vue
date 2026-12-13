<script setup>
import { onMounted, ref } from 'vue'
import { get, post, patch, del, initials } from '../api.js'
import Icon from '../components/Icon.vue'
import PageHeader from '../components/PageHeader.vue'
import Notice from '../components/Notice.vue'
import EmptyState from '../components/EmptyState.vue'
import LoadingState from '../components/LoadingState.vue'

const teams = ref(null)
const f = ref({ name: '', description: '' })
const error = ref('')
const ok = ref('')
const showForm = ref(false)
async function load() { teams.value = await get('/teams') }
onMounted(() => load().catch((e) => { error.value = e.message; teams.value = [] }))
async function run(fn, msg) {
  error.value = ''
  ok.value = ''
  try { await fn(); await load(); ok.value = msg || '' } catch (e) { error.value = e.message }
}
const create = () => run(async () => {
  await post('/teams', { name: f.value.name, description: f.value.description || null })
  f.value = { name: '', description: '' }
  showForm.value = false
}, 'Team created. Pick it when you create or edit a bot.')
const save = (t) => run(() => patch(`/teams/${t.id}`, { description: t.description }), `Saved ${t.name}.`)
const remove = (t) => confirm(`Delete the team ${t.name}? Its bots stay, without a team.`) && run(() => del(`/teams/${t.id}`), 'Team deleted.')
</script>

<template>
  <div class="page">
    <PageHeader title="Teams">
      <template #lead>A team is a group of your bots that work together. Teammates see each other in
        <code>list_contacts</code>, and all your bots can talk to each other without approval.</template>
      <button class="btn primary" :aria-expanded="showForm" @click="showForm = !showForm"><Icon :name="showForm ? 'x' : 'plus'" />{{ showForm ? 'Cancel' : 'New team' }}</button>
    </PageHeader>
    <Notice v-if="error" kind="error" dismissible @dismiss="error = ''">{{ error }}</Notice>
    <Notice v-if="ok" kind="success" dismissible @dismiss="ok = ''">{{ ok }}</Notice>

    <form v-if="showForm" class="card" @submit.prevent="create">
      <div class="card-head"><h2>New team</h2></div>
      <div class="card-body grid-2">
        <div class="field"><label for="n">Name</label><input id="n" v-model="f.name" required placeholder="research-team" /></div>
        <div class="field"><label for="d">Description <span class="opt">(optional)</span></label><input id="d" v-model="f.description" placeholder="What this team does" /></div>
      </div>
      <div class="card-foot"><button class="btn primary" :disabled="!f.name">Create team</button></div>
    </form>

    <LoadingState v-if="teams === null" />
    <div v-else-if="teams.length" class="teams-grid" :class="{ 'mt-1': showForm }">
      <div v-for="t in teams" :key="t.id" class="card">
        <div class="card-head">
          <div class="row"><span class="glyph accent"><Icon name="team" /></span><div><h2>{{ t.name }}</h2>
            <p>{{ t.bots.length }} {{ t.bots.length === 1 ? 'bot' : 'bots' }}</p></div></div>
          <button class="btn ghost sm icon-only" :aria-label="'Delete team ' + t.name" title="Delete team" @click="remove(t)"><Icon name="trash" /></button>
        </div>
        <div class="card-body">
          <form class="inline-form" @submit.prevent="save(t)">
            <label :for="'td' + t.id" class="sr-only">Description of {{ t.name }}</label>
            <input :id="'td' + t.id" v-model="t.description" placeholder="What this team does" />
            <button class="btn sm">Save</button>
          </form>
          <ul v-if="t.bots.length" class="list mt-1">
            <li v-for="b in t.bots" :key="b.id">
              <RouterLink :to="'/bots/' + b.id" class="list-item">
                <span class="glyph">{{ initials(b.handle) }}</span>
                <span class="main"><span class="title mono">{{ b.handle }}</span><span v-if="b.role" class="sub">{{ b.role }}</span></span>
              </RouterLink>
            </li>
          </ul>
          <p v-else class="hint">No bots yet. Pick this team when you create or edit a bot.</p>
        </div>
      </div>
    </div>
    <div v-else-if="!showForm" class="card">
      <EmptyState icon="team" title="No teams yet">
        Teams are optional. Make one when several of your bots work on the same kind of job, like a research team.
        <template #actions><button class="btn primary" @click="showForm = true"><Icon name="plus" />Create a team</button></template>
      </EmptyState>
    </div>
  </div>
</template>
