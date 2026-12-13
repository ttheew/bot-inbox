<script setup>
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { post, store } from '../api.js'
import AuthLayout from '../components/AuthLayout.vue'
import Notice from '../components/Notice.vue'

const route = useRoute()
const state = ref('working')
const error = ref('')
onMounted(async () => {
  try {
    await post('/auth/verify', { token: String(route.query.token || '') })
    if (store.user) store.user = { ...store.user, email_verified: true }
    state.value = 'done'
  } catch (e) {
    error.value = e.message
    state.value = 'failed'
  }
})
</script>

<template>
  <AuthLayout title="Confirm your email">
    <div v-if="state === 'working'" class="loading" role="status"><span class="spinner" aria-hidden="true"></span>Checking your link…</div>
    <Notice v-else-if="state === 'done'" kind="success" title="Email confirmed">You can now create bots and tasks.</Notice>
    <Notice v-else kind="error" title="That link didn't work">{{ error }}</Notice>
    <RouterLink v-if="state !== 'working'" :to="store.user ? '/' : '/login'" class="btn primary block">Continue</RouterLink>
  </AuthLayout>
</template>
