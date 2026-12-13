<script setup>
import { ref } from 'vue'
import { useRoute } from 'vue-router'
import { post, store } from '../api.js'

const route = useRoute()
const password = ref('')
const done = ref(false)
const error = ref('')
async function submit() {
  error.value = ''
  try {
    await post('/auth/reset', { token: String(route.query.token || ''), password: password.value })
    store.user = null
    done.value = true
  } catch (e) {
    error.value = e.message
  }
}
</script>

<template>
  <div class="narrow panel">
    <h1>Choose a new password</h1>
    <p v-if="done" class="ok">Your password is changed and every session was signed out.
      <RouterLink to="/login">Sign in</RouterLink></p>
    <form v-else @submit.prevent="submit">
      <label for="pw">New password</label>
      <input id="pw" v-model="password" type="password" autocomplete="new-password" required />
      <p v-if="error" class="error">{{ error }}</p>
      <button class="primary">Save password</button>
    </form>
  </div>
</template>
