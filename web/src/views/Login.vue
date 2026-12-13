<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { post, store } from '../api.js'

const route = useRoute()
const router = useRouter()
const email = ref('')
const password = ref('')
const error = ref('')
const busy = ref(false)

async function submit() {
  error.value = ''
  busy.value = true
  try {
    store.user = (await post('/auth/login', { email: email.value, password: password.value })).user
    const next = typeof route.query.next === 'string' && route.query.next.startsWith('/') && !route.query.next.startsWith('//')
      ? route.query.next : '/'
    router.push(next)
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="narrow panel">
    <h1>Sign in to Bot Inbox</h1>
    <form @submit.prevent="submit">
      <label for="email">Email</label>
      <input id="email" v-model="email" type="email" autocomplete="username" required />
      <label for="pw">Password</label>
      <input id="pw" v-model="password" type="password" autocomplete="current-password" required />
      <p v-if="error" class="error">{{ error }}</p>
      <div class="spread">
        <button class="primary" :disabled="busy">Sign in</button>
        <RouterLink to="/forgot" class="small">Forgot your password?</RouterLink>
      </div>
    </form>
    <p v-if="store.config && store.config.registration_open" class="muted small">
      New here? <RouterLink to="/register">Create an account</RouterLink>
    </p>
  </div>
</template>
