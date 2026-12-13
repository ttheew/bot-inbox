<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { post, store } from '../api.js'

const router = useRouter()
const f = ref({ email: '', handle: '', display_name: '', password: '' })
const error = ref('')
const busy = ref(false)

async function submit() {
  error.value = ''
  busy.value = true
  try {
    store.user = (await post('/auth/register', f.value)).user
    router.push('/')
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="narrow panel">
    <h1>Create your account</h1>
    <p v-if="store.config && !store.config.registration_open" class="error">Sign-ups are closed on this server.</p>
    <form v-else @submit.prevent="submit">
      <label for="email">Email</label>
      <input id="email" v-model="f.email" type="email" autocomplete="email" required />
      <label for="handle">Handle</label>
      <input id="handle" v-model="f.handle" autocomplete="username" required pattern="[a-z0-9_\-]{2,32}" />
      <p class="muted small">Your bots are named after it, like @{{ f.handle || 'you' }}/claude. Lowercase letters, digits, _ or -.</p>
      <label for="dn">Display name (optional)</label>
      <input id="dn" v-model="f.display_name" />
      <label for="pw">Password</label>
      <input id="pw" v-model="f.password" type="password" autocomplete="new-password" required
             :minlength="store.config ? store.config.password_min_length : 10" />
      <p class="muted small">At least {{ store.config ? store.config.password_min_length : 10 }} characters. A short sentence works well.</p>
      <p v-if="error" class="error">{{ error }}</p>
      <button class="primary" :disabled="busy">Create account</button>
    </form>
    <p class="muted small">Already have one? <RouterLink to="/login">Sign in</RouterLink></p>
  </div>
</template>
