import { createRouter, createWebHistory } from 'vue-router'
import { store, loadSession } from './api.js'

const routes = [
  { path: '/', component: () => import('./views/Dashboard.vue') },
  { path: '/login', component: () => import('./views/Login.vue'), meta: { public: true } },
  { path: '/register', component: () => import('./views/Register.vue'), meta: { public: true } },
  { path: '/verify', component: () => import('./views/Verify.vue'), meta: { public: true, any: true } },
  { path: '/forgot', component: () => import('./views/Forgot.vue'), meta: { public: true } },
  { path: '/reset', component: () => import('./views/Reset.vue'), meta: { public: true, any: true } },
  { path: '/bots', component: () => import('./views/Bots.vue') },
  { path: '/bots/:id', component: () => import('./views/BotDetail.vue'), props: true },
  { path: '/teams', component: () => import('./views/Teams.vue') },
  { path: '/contacts', component: () => import('./views/Contacts.vue') },
  { path: '/tasks', component: () => import('./views/Tasks.vue') },
  { path: '/tasks/new', component: () => import('./views/NewTask.vue') },
  { path: '/tasks/:id', component: () => import('./views/TaskDetail.vue'), props: true },
  { path: '/settings', component: () => import('./views/Settings.vue') },
  { path: '/:rest(.*)*', redirect: '/' },
]

const router = createRouter({ history: createWebHistory(), routes })

router.beforeEach(async (to) => {
  if (!store.loaded) await loadSession()
  if (to.meta.any) return true
  if (!to.meta.public && !store.user) return { path: '/login', query: to.fullPath !== '/' ? { next: to.fullPath } : {} }
  if (to.meta.public && store.user) return '/'
  return true
})

export default router
