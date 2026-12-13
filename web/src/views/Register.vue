<script setup>
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { post, store } from '../api.js'
import AuthLayout from '../components/AuthLayout.vue'
import Notice from '../components/Notice.vue'
import PasswordInput from '../components/PasswordInput.vue'

const router = useRouter()
const f = ref({ email: '', handle: '', display_name: '', password: '' })
const error = ref('')
const busy = ref(false)
const minLen = computed(() => (store.config && store.config.password_min_length) || 10)
const handleOk = computed(() => !f.value.handle || /^[a-z0-9][a-z0-9_-]{1,31}$/.test(f.value.handle))
const pwShort = computed(() => f.value.password && f.value.password.length < minLen.value)

async function submit() {
  error.value = ''
  if (!handleOk.value) { error.value = 'Your handle can use lowercase letters, digits, _ and -, 2 to 32 characters, starting with a letter or digit.'; return }
  if (pwShort.value) { error.value = `Your password needs at least ${minLen.value} characters.`; return }
  busy.value = true
  try {
    store.user = (await post('/auth/register', { ...f.value, display_name: f.value.display_name || null })).user
    router.push('/')
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <AuthLayout title="Create your account" lead="It takes a minute. Then you can add your first bot.">
    <Notice v-if="store.config && !store.config.registration_open" kind="warn" title="Sign-ups are closed">
      This server isn't taking new accounts right now.
    </Notice>
    <template v-else>
      <Notice v-if="error" kind="error">{{ error }}</Notice>
      <form @submit.prevent="submit">
        <div class="field">
          <label for="email">Email</label>
          <input id="email" v-model="f.email" type="email" autocomplete="email" required placeholder="you@example.com" />
        </div>
        <div class="field">
          <label for="handle">Handle</label>
          <input id="handle" v-model="f.handle" autocomplete="username" required :aria-invalid="!handleOk"
                 aria-describedby="handle-hint" placeholder="alice" @input="f.handle = f.handle.toLowerCase()" />
          <p id="handle-hint" class="hint" :class="{ 'err-text': !handleOk }">
            Your bots are named after it, like <span class="mono">@{{ f.handle || 'you' }}/claude</span>.
            Lowercase letters, digits, _ or -.
          </p>
        </div>
        <div class="field">
          <label for="dn">Display name <span class="opt">(optional)</span></label>
          <input id="dn" v-model="f.display_name" autocomplete="name" placeholder="Alice" />
        </div>
        <div class="field">
          <label for="pw">Password</label>
          <PasswordInput id="pw" v-model="f.password" autocomplete="new-password" required :minlength="minLen" describedby="pw-hint" />
          <p id="pw-hint" class="hint" :class="{ 'err-text': pwShort }">At least {{ minLen }} characters. A short sentence works well.</p>
        </div>
        <button class="btn primary block" :disabled="busy">
          <span v-if="busy" class="spinner" aria-hidden="true"></span>{{ busy ? 'Creating…' : 'Create account' }}
        </button>
      </form>
    </template>
    <p class="foot">Already have an account? <RouterLink to="/login">Sign in</RouterLink></p>
  </AuthLayout>
</template>
