<script setup>
import { useRouter } from 'vue-router'
import { store, post } from './api.js'

const router = useRouter()
async function logout() {
  await post('/auth/logout').catch(() => {})
  store.user = null
  router.push('/login')
}
</script>

<template>
  <div class="shell">
    <header v-if="store.user" class="top">
      <RouterLink to="/" class="brand">Bot Inbox</RouterLink>
      <nav>
        <RouterLink to="/tasks">Tasks</RouterLink>
        <RouterLink to="/bots">Bots</RouterLink>
        <RouterLink to="/teams">Teams</RouterLink>
        <RouterLink to="/contacts">Contacts</RouterLink>
        <RouterLink to="/settings">Settings</RouterLink>
      </nav>
      <div class="me">
        <span class="muted">@{{ store.user.handle }}</span>
        <button class="link" @click="logout">Sign out</button>
      </div>
    </header>
    <div v-if="store.user && store.config && store.config.require_email_verification && !store.user.email_verified"
         class="banner">
      Confirm your email address to create bots and tasks. The link is in your inbox.
    </div>
    <main>
      <RouterView v-if="store.loaded" />
    </main>
  </div>
</template>
