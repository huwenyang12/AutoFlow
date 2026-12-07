
import { createRouter, createWebHashHistory } from 'vue-router'
import { checkSession, clearSession } from '../utils/auth'

const Dashboard = () => import('../views/Dashboard.vue')
const Records = () => import('../views/Records.vue')
const Tasks = () => import('../views/Tasks.vue')
const Login = () => import('../views/Login.vue')
const Ops = () => import('../views/Ops.vue')

const routes = [
  { path: '/login', name: 'login', component: Login, meta: { title: '用户登录', public: true } },
  { path: '/', name: 'dashboard', component: Dashboard, meta: { title: '巡检总览' } },
  { path: '/runs', name: 'runs', component: Records, props: { kind: 'runs' }, meta: { title: '巡检记录' } },
  { path: '/tasks', name: 'tasks', component: Tasks, meta: { title: '任务配置' } },
  { path: '/alerts', name: 'alerts', component: Records, props: { kind: 'alerts' }, meta: { title: '异常监控' } },
  { path: '/mails', name: 'mails', component: Records, props: { kind: 'mails' }, meta: { title: '邮件管理' } },
  { path: '/:pathMatch(.*)*', redirect: '/' },
  { path: '/ops', name: 'ops', component: Ops, meta: { title: '系统运维' } }
]

const router = createRouter({
  history: createWebHashHistory(),
  routes
})

router.beforeEach(async to => {
  document.title = `${to.meta.title || '系统管理'} - AutoFlow`

  if (to.meta.public) return true

  try {
    await checkSession()
    return true
  } catch (err) {
    clearSession()
    return {
      name: 'login',
      query: {
        redirect: to.path,
        ...(err.status !== 401 ? { reason: 'unavailable' } : {})
      },
      replace: true
    }
  }
})

export default router
