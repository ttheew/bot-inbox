import { createRouter, createWebHistory } from 'vue-router'
import { store, loadSession, refreshCounts } from './api.js'

const routes = [
  { path: '/', component: () => import('./views/Dashboard.vue'), meta: { title: 'Overview' } },
  { path: '/login', component: () => import('./views/Login.vue'), meta: { public: true, title: 'Sign in' } },
  { path: '/register', component: () => import('./views/Register.vue'), meta: { public: true, title: 'Create account' } },
  { path: '/verify', component: () => import('./views/Verify.vue'), meta: { public: true, any: true, title: 'Confirm email' } },
  { path: '/forgot', component: () => import('./views/Forgot.vue'), meta: { public: true, title: 'Reset password' } },
  { path: '/reset', component: () => import('./views/Reset.vue'), meta: { public: true, any: true, title: 'New password' } },
  { path: '/bots', component: () => import('./views/Bots.vue'), meta: { title: 'Bots' } },
  { path: '/bots/new', component: () => import('./views/NewBot.vue'), meta: { title: 'New bot' } },
  { path: '/bots/:id', component: () => import('./views/BotDetail.vue'), props: true, meta: { title: 'Bot' } },
  { path: '/teams', component: () => import('./views/Teams.vue'), meta: { title: 'Teams' } },
  { path: '/contacts', component: () => import('./views/Contacts.vue'), meta: { title: 'Contacts' } },
  { path: '/tasks', component: () => import('./views/Tasks.vue'), meta: { title: 'Tasks' } },
  { path: '/tasks/new', component: () => import('./views/NewTask.vue'), meta: { title: 'Assign a task' } },
  { path: '/tasks/:id', component: () => import('./views/TaskDetail.vue'), props: true, meta: { title: 'Task' } },
  { path: '/authorize', component: () => import('./views/Authorize.vue'), meta: { public: true, any: true, title: 'Connect an app' } },
  { path: '/settings', component: () => import('./views/Settings.vue'), meta: { title: 'Settings' } },
  { path: '/:rest(.*)*', redirect: '/' },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior: (to, from, saved) => saved || { top: 0 },
})

router.beforeEach(async (to) => {
  if (!store.loaded) await loadSession()
  if (to.meta.any) return true
  if (!to.meta.public && !store.user) return { path: '/login', query: to.fullPath !== '/' ? { next: to.fullPath } : {} }
  if (to.meta.public && store.user) return '/'
  return true
})

router.afterEach((to) => {
  document.title = to.meta.title ? `${to.meta.title} · Bot Inbox` : 'Bot Inbox'
  if (store.user) refreshCounts()
})

export default router
