<script setup>
import { ref } from 'vue'
import { useRoute } from 'vue-router'
import { post, store } from '../api.js'
import AuthLayout from '../components/AuthLayout.vue'
import Notice from '../components/Notice.vue'
import PasswordInput from '../components/PasswordInput.vue'

const route = useRoute()
const password = ref('')
const done = ref(false)
const error = ref('')
const busy = ref(false)
async function submit() {
  error.value = ''
  busy.value = true
  try {
    await post('/auth/reset', { token: String(route.query.token || ''), password: password.value })
    store.user = null
    done.value = true
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <AuthLayout title="Choose a new password">
    <template v-if="done">
      <Notice kind="success" title="Password changed">Every session was signed out, so sign in again with the new one.</Notice>
      <RouterLink to="/login" class="btn primary block">Sign in</RouterLink>
    </template>
    <form v-else @submit.prevent="submit">
      <Notice v-if="error" kind="error">{{ error }}</Notice>
      <div class="field">
        <label for="pw">New password</label>
        <PasswordInput id="pw" v-model="password" autocomplete="new-password" required
                       :minlength="store.config ? store.config.password_min_length : 10" />
      </div>
      <button class="btn primary block" :disabled="busy">Save password</button>
    </form>
  </AuthLayout>
</template>
