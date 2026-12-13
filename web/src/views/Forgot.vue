<script setup>
import { ref } from 'vue'
import { post } from '../api.js'
import AuthLayout from '../components/AuthLayout.vue'
import Notice from '../components/Notice.vue'

const email = ref('')
const done = ref('')
const error = ref('')
const busy = ref(false)
async function submit() {
  error.value = ''
  busy.value = true
  try {
    done.value = (await post('/auth/forgot', { email: email.value })).detail
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <AuthLayout title="Reset your password" lead="We'll email you a link to choose a new one.">
    <Notice v-if="done" kind="success" title="Check your inbox">{{ done }}</Notice>
    <form v-else @submit.prevent="submit">
      <Notice v-if="error" kind="error">{{ error }}</Notice>
      <div class="field">
        <label for="email">Email</label>
        <input id="email" v-model="email" type="email" autocomplete="email" required placeholder="you@example.com" />
      </div>
      <button class="btn primary block" :disabled="busy || !email">
        <span v-if="busy" class="spinner" aria-hidden="true"></span>Send reset link
      </button>
    </form>
    <p class="foot"><RouterLink to="/login">Back to sign in</RouterLink></p>
  </AuthLayout>
</template>
