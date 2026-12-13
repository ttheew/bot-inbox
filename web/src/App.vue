<script setup>
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { store, post, setTheme, initials } from './api.js'
import Icon from './components/Icon.vue'
import BrandMark from './components/BrandMark.vue'

const route = useRoute()
const router = useRouter()
const menuOpen = ref(false)
watch(() => route.fullPath, () => (menuOpen.value = false))
// Signed out elsewhere (or the session expired): go to the sign-in page instead of showing a broken screen.
watch(() => store.user, (u) => {
  if (!u && store.loaded && !route.meta.public) router.replace({ path: '/login', query: route.fullPath !== '/' ? { next: route.fullPath } : {} })
})

const nav = computed(() => {
  const c = store.counts || {}
  return [
    { to: '/', label: 'Overview', icon: 'home' },
    { to: '/tasks', label: 'Tasks', icon: 'tasks', count: c.tasks_need_you },
    { to: '/bots', label: 'Bots', icon: 'bot', count: c.bots_failing_wakes },
    { to: '/teams', label: 'Teams', icon: 'team' },
    { to: '/contacts', label: 'Contacts', icon: 'contacts', count: c.contact_requests },
  ]
})
const tabbar = computed(() => nav.value.filter((n) => n.to !== '/teams').map((n) => (n.to === '/' ? { ...n, short: 'Home' } : n)))
const isActive = (to) => (to === '/' ? route.path === '/' : route.path === to || route.path.startsWith(to + '/'))
const themes = [
  { k: 'light', icon: 'sun', label: 'Light theme' },
  { k: 'dark', icon: 'moon', label: 'Dark theme' },
  { k: 'system', icon: 'monitor', label: 'Match system theme' },
]
const nextTheme = computed(() => themes[(themes.findIndex((t) => t.k === store.theme) + 1) % themes.length])
const currentTheme = computed(() => themes.find((t) => t.k === store.theme) || themes[2])
const unverified = computed(() => store.user && store.config && store.config.require_email_verification && !store.user.email_verified)

async function logout() {
  await post('/auth/logout').catch(() => {})
  store.user = null
  store.counts = null
  router.push('/login')
}
</script>

<template>
  <template v-if="store.loaded">
    <RouterView v-if="route.meta.public" />
    <div v-else-if="store.user" class="app">
      <a href="#main" class="skip">Skip to content</a>
      <header class="topbar">
        <RouterLink to="/" class="brand"><BrandMark />Bot Inbox</RouterLink>
        <RouterLink to="/settings" class="avatar" aria-label="Settings">{{ initials(store.user.display_name || store.user.handle) }}</RouterLink>
      </header>
      <button v-if="menuOpen" class="scrim open" type="button" aria-label="Close menu" @click="menuOpen = false"></button>

      <aside id="sidebar" class="sidebar" :class="{ open: menuOpen }" aria-label="Main">
        <div class="spread">
          <RouterLink to="/" class="brand"><BrandMark />Bot Inbox</RouterLink>
        </div>
        <nav class="nav" aria-label="Sections">
          <RouterLink v-for="n in nav" :key="n.to" :to="n.to" :class="{ active: isActive(n.to) }"
                      :aria-current="isActive(n.to) ? 'page' : undefined">
            <Icon :name="n.icon" />{{ n.label }}
            <span v-if="n.count" class="count">{{ n.count }}<span class="sr-only"> need attention</span></span>
          </RouterLink>
          <div class="nav-label">Account</div>
          <RouterLink to="/settings" :class="{ active: isActive('/settings') }" :aria-current="isActive('/settings') ? 'page' : undefined">
            <Icon name="settings" />Settings
          </RouterLink>
        </nav>
        <div class="sidebar-foot">
          <RouterLink to="/settings" class="me">
            <span class="avatar" aria-hidden="true">{{ initials(store.user.display_name || store.user.handle) }}</span>
            <span class="me-text">
              <span class="me-name">{{ store.user.display_name || store.user.handle }}</span>
              <span class="me-handle">@{{ store.user.handle }}</span>
            </span>
          </RouterLink>
          <div class="foot-actions">
            <button class="btn ghost sm" type="button" :title="currentTheme.label + ' (click to change)'"
                    :aria-label="currentTheme.label + '. Switch to ' + nextTheme.label.toLowerCase()" @click="setTheme(nextTheme.k)">
              <Icon :name="currentTheme.icon" />Theme
            </button>
            <button class="btn ghost sm" type="button" @click="logout"><Icon name="logout" />Sign out</button>
          </div>
        </div>
      </aside>

      <div class="content">
        <div v-if="unverified" class="banner" role="status">
          <Icon name="alert" />Confirm your email address to create bots and tasks. The link is in your inbox.
          <RouterLink to="/settings">Resend it</RouterLink>
        </div>
        <main id="main" tabindex="-1">
          <RouterView />
        </main>
      </div>

      <nav class="tabbar" aria-label="Quick links">
        <RouterLink v-for="n in tabbar" :key="n.to" :to="n.to" :class="{ active: isActive(n.to) }"
                    :aria-current="isActive(n.to) ? 'page' : undefined">
          <span class="tb-icon"><Icon :name="n.icon" /><span v-if="n.count" class="dot">{{ n.count }}<span class="sr-only"> need attention</span></span></span>
          {{ n.short || n.label }}
        </RouterLink>
        <button type="button" :class="{ active: menuOpen || isActive('/teams') || isActive('/settings') }" :aria-expanded="menuOpen"
                aria-controls="sidebar" @click="menuOpen = !menuOpen">
          <span class="tb-icon"><Icon name="menu" /></span>More
        </button>
      </nav>
    </div>
  </template>
</template>
