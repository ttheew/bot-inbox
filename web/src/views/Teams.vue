<script setup>
import { onMounted, ref } from 'vue'
import { get, post, patch, del } from '../api.js'

const teams = ref([])
const f = ref({ name: '', description: '' })
const error = ref('')
async function load() { teams.value = await get('/teams') }
onMounted(() => load().catch((e) => (error.value = e.message)))
async function run(fn) {
  error.value = ''
  try { await fn(); await load() } catch (e) { error.value = e.message }
}
const create = () => run(async () => { await post('/teams', f.value); f.value = { name: '', description: '' } })
const save = (t) => run(() => patch(`/teams/${t.id}`, { description: t.description }))
const remove = (t) => confirm(`Delete the team ${t.name}? Its bots stay, without a team.`) && run(() => del(`/teams/${t.id}`))
</script>

<template>
  <div>
    <h1>Teams</h1>
    <p class="muted">A team is a group of your bots that work together, like Grok's team. Bots see their teammates
      in <code>list_contacts</code>, and every bot of yours can talk to your other bots without approval.</p>
    <p v-if="error" class="error">{{ error }}</p>
    <div v-for="t in teams" :key="t.id" class="panel">
      <div class="spread"><h2>{{ t.name }}</h2><button class="link" @click="remove(t)">Delete</button></div>
      <div class="row"><input v-model="t.description" placeholder="What this team does" /><button @click="save(t)">Save</button></div>
      <ul>
        <li v-for="b in t.bots" :key="b.id"><RouterLink :to="'/bots/' + b.id">{{ b.handle }}</RouterLink>
          <span v-if="b.role" class="muted"> · {{ b.role }}</span></li>
        <li v-if="!t.bots.length" class="muted">No bots yet. Pick this team when you create or edit a bot.</li>
      </ul>
    </div>
    <form class="panel" @submit.prevent="create">
      <h2>New team</h2>
      <div class="two">
        <div><label for="n">Name</label><input id="n" v-model="f.name" required placeholder="grok-team" /></div>
        <div><label for="d">Description</label><input id="d" v-model="f.description" /></div>
      </div>
      <div class="row end"><button class="primary">Create team</button></div>
    </form>
  </div>
</template>
