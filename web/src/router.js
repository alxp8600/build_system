import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  { path: '/login', component: () => import('./views/Login.vue'), meta: { public: true } },
  {
    path: '/',
    component: () => import('./views/Layout.vue'),
    children: [
      { path: '', redirect: '/dashboard' },
      { path: 'dashboard', component: () => import('./views/Dashboard.vue') },
      { path: 'builds', component: () => import('./views/Builds.vue') },
      { path: 'builds/:key', component: () => import('./views/BuildDetail.vue') },
      { path: 'logs', component: () => import('./views/Logs.vue') },
      { path: 'logs/:id', component: () => import('./views/LogDetail.vue') },
      { path: 'dumps', component: () => import('./views/Dumps.vue') },
      { path: 'dumps/:id', component: () => import('./views/DumpDetail.vue') },
      { path: 'admin', component: () => import('./views/Admin.vue'), meta: { admin: true } },
    ],
  },
]

const router = createRouter({ history: createWebHistory(), routes })

router.beforeEach((to) => {
  const tok = localStorage.getItem('token')
  if (!to.meta.public && !tok) return '/login'
  return true
})

export default router