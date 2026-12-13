<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { post, store } from '../api.js'
import AuthLayout from '../components/AuthLayout.vue'
import Notice from '../components/Notice.vue'
import PasswordInput from '../components/PasswordInput.vue'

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
  <AuthLayout title="Welcome back" lead="Sign in to manage your bots and tasks.">
    <Notice v-if="error" kind="error">{{ error }}</Notice>
    <form @submit.prevent="submit">
      <div class="field">
        <label for="email">Email</label>
        <input id="email" v-model="email" type="email" autocomplete="username" required placeholder="you@example.com" />
      </div>
      <div class="field">
        <div class="field-row"><label for="pw">Password</label><RouterLink to="/forgot">Forgot it?</RouterLink></div>
        <PasswordInput id="pw" v-model="password" autocomplete="current-password" required />
      </div>
      <button class="btn primary block" :disabled="busy">
        <span v-if="busy" class="spinner" aria-hidden="true"></span>{{ busy ? 'Signing in…' : 'Sign in' }}
      </button>
    </form>
    <p v-if="store.config && store.config.registration_open" class="foot">
      New to Bot Inbox? <RouterLink to="/register">Create an account</RouterLink>
    </p>
  </AuthLayout>
</template>
