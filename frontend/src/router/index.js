
import { createRouter, createWebHashHistory } from 'vue-router'
import Dashboard from '../views/Dashboard.vue'
import Records from '../views/Records.vue'
import Tasks from '../views/Tasks.vue'

const routes = [
  { path: '/', name: 'dashboard', component: Dashboard, meta: { title: '巡检总览' } },
  { path: '/runs', name: 'runs', component: Records, props: { kind: 'runs' }, meta: { title: '巡检记录' } },
  { path: '/tasks', name: 'tasks', component: Tasks, meta: { title: '任务配置' } },
  { path: '/alerts', name: 'alerts', component: Records, props: { kind: 'alerts' }, meta: { title: '异常监控' } },
  { path: '/mails', name: 'mails', component: Records, props: { kind: 'mails' }, meta: { title: '邮件管理' } },
  { path: '/:pathMatch(.*)*', redirect: '/' }
]

export default createRouter({
  history: createWebHashHistory(),
  routes
})
