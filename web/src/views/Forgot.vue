<script setup>
import { ref } from 'vue'
import { post } from '../api.js'

const email = ref('')
const done = ref('')
const error = ref('')
async function submit() {
  error.value = ''
  try {
    done.value = (await post('/auth/forgot', { email: email.value })).detail
  } catch (e) {
    error.value = e.message
  }
}
</script>

<template>
  <div class="narrow panel">
    <h1>Reset your password</h1>
    <p v-if="done" class="ok">{{ done }}</p>
    <form v-else @submit.prevent="submit">
      <label for="email">Email</label>
      <input id="email" v-model="email" type="email" required />
      <p v-if="error" class="error">{{ error }}</p>
      <button class="primary">Send reset link</button>
    </form>
    <p class="small"><RouterLink to="/login">Back to sign in</RouterLink></p>
  </div>
</template>
