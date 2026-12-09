import { createRouter, createWebHistory } from 'vue-router'
import { getToken, removeToken, setRole, setUsername } from '../composables/useWebSocket'

const routes = [
  { path: '/crowd', redirect: to => ({path:'/tasks',query:{...to.query,tab:'collect'}}) },
  { path: '/', name: 'Home', component: () => import('../views/Home.vue') },
  { path: '/login', name: 'Login', component: () => import('../views/Login.vue'), meta: { public: true } },
  { path: '/dashboard', name: 'Dashboard', component: () => import('../views/Dashboard.vue') },
  { path: '/evaluation', name: 'Evaluation', redirect: '/tasks' },
  { path: '/tasks', name: 'TaskList', component: () => import('../views/EvaluationHub.vue') },
  { path: '/tasks/:taskId', name: 'TaskDetail', component: () => import('../views/TaskDetail.vue') },
  { path: '/questions', name: 'Questions', component: () => import('../views/Questions.vue') },
  { path: '/metric-guide', name: 'MetricGuide', component: () => import('../views/MetricGuide.vue') },
  { path: '/history', name: 'History', redirect: { path: '/tasks', query: { tab: 'legacy' } } },
  { path: '/citation-sources', name: 'CitationSources', component: () => import('../views/CitationSources.vue') },
  { path: '/action-plan', name: 'ActionPlan', component: () => import('../views/ActionPlan.vue') },
  { path: '/settings', name: 'Settings', component: () => import('../views/Settings.vue') },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
})

// 路由守卫：未登录跳转登录页（所有非 public 路由都需要登录）
router.beforeEach(async (to, from, next) => {
  if (to.meta.public || to.path === '/login') {
    return next()
  }

  // 无 token → 直接跳登录页
  const token = getToken()
  if (!token) {
    return next(['TaskList','TaskDetail'].includes(to.name) ? {path:'/login',query:{next:to.fullPath}} : '/login')
  }

  // 验证 token 有效性
  try {
    const res = await fetch('/api/auth/check', {
      headers: { 'Authorization': `Bearer ${token}` }
    })
    const data = await res.json()
    if (!data.data?.authenticated) {
      removeToken()
      return next(['TaskList','TaskDetail'].includes(to.name) ? {path:'/login',query:{next:to.fullPath}} : '/login')
    }
    // 同步 role/username（服务端可能更新了角色）
    if (data.data?.role) setRole(data.data.role)
    if (data.data?.username) setUsername(data.data.username)
  } catch (e) {
    // 网络错误不拦截，让页面正常加载
  }

  next()
})

export default router
