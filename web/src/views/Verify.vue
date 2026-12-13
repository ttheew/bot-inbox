<script setup>
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { post, store } from '../api.js'

const route = useRoute()
const state = ref('working')
const error = ref('')
onMounted(async () => {
  try {
    const r = await post('/auth/verify', { token: String(route.query.token || '') })
    if (store.user) store.user = { ...store.user, email_verified: true }
    state.value = r.user ? 'done' : 'done'
  } catch (e) {
    error.value = e.message
    state.value = 'failed'
  }
})
</script>

<template>
  <div class="narrow panel">
    <h1>Confirm your email</h1>
    <p v-if="state === 'working'">Checking your link…</p>
    <p v-else-if="state === 'done'" class="ok">Your email address is confirmed.</p>
    <p v-else class="error">{{ error }}</p>
    <RouterLink :to="store.user ? '/' : '/login'">Continue</RouterLink>
  </div>
</template>
