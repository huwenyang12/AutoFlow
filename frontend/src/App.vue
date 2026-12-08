
<script setup>
import { computed, ref, watch, onBeforeUnmount } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { api } from './api'
import { useRequest } from './composables/useRequest'
import { formatTime } from './utils/inspection'
import { currentUser, logout } from './utils/auth'

const route = useRoute()
const router = useRouter()
const loggingOut = ref(false)
const { data: worker, loading, error, run, cancel } = useRequest()
let timer = null

const menus = [
  { path: '/', title: '巡检总览', icon: '▦' },
  { path: '/runs', title: '巡检记录', icon: '▤' },
  { path: '/tasks', title: '任务配置', icon: '◷' },
  { path: '/alerts', title: '异常监控', icon: '△' },
  { path: '/mails', title: '邮件管理', icon: '✉' },
  { path: '/ops', title: '系统运维', icon: '⚙' }
]

const workerMeta = computed(() => {
  const value = worker.value
  if (error.value) return { text: '状态获取失败', type: 'danger' }
  if (!value) return { text: '正在检测服务', type: 'info' }
  if (value.status === 'not_started') return { text: '采集服务未启动', type: 'danger' }
  if (value.stale) return { text: '采集心跳失效', type: 'danger' }
  if (value.status === 'degraded') return { text: '采集服务异常', type: 'warning' }
  if (value.status === 'running') return { text: '正在采集', type: 'primary' }
  if (value.status === 'local_only') return { text: '本地测试模式', type: 'warning' }
  if (value.status === 'ok') return { text: '采集服务正常', type: 'success' }
  return { text: '采集状态未知', type: 'info' }
})

function refreshWorker() {
  if (currentUser.value && !loading.value) {
    run(signal => api.workerStatus(signal), true)
  }
}

function stopPolling() {
  clearInterval(timer)
  timer = null
  cancel()
  worker.value = null
}

watch(
  () => route.name === 'login' || !currentUser.value,
  inactive => {
    stopPolling()
    if (!inactive) {
      refreshWorker()
      timer = setInterval(refreshWorker, 30000)
    }
  },
  { immediate: true }
)

async function handleLogout() {
  if (loggingOut.value) return
  loggingOut.value = true
  try {
    await logout()
    await router.replace({ name: 'login' })
    ElMessage.success('已退出登录')
  } catch (err) {
    ElMessage.error(err.message || '退出登录失败，请重试')
  } finally {
    loggingOut.value = false
  }
}

onBeforeUnmount(stopPolling)
</script>

<template>
  <router-view v-if="route.name === 'login'" />

  <div v-else-if="currentUser" class="app-shell">
    <aside class="sidebar">
      <div class="brand">
        <img class="brand-icon" src="/logo.png" alt="AutoFlow" />
        <div>
          <strong>AutoFlow</strong>
          <small>自动化巡检管理平台</small>
        </div>
      </div>

      <div class="menu-caption">巡检管理</div>

      <el-menu
        router
        :default-active="route.path"
        background-color="#17263b"
        text-color="#b7c4d6"
        active-text-color="#ffffff"
      >
        <el-menu-item
          v-for="item in menus"
          :key="item.path"
          :index="item.path"
        >
          <span class="menu-icon">{{ item.icon }}</span>
          <span>{{ item.title }}</span>
        </el-menu-item>
      </el-menu>

      <div class="sidebar-footer">AutoFlow V1.0.0</div>
    </aside>

    <main class="main-shell">
      <header class="topbar">
        <div class="breadcrumb">AutoFlow / {{ route.meta.title }}</div>
        <div class="worker-info">
          <span class="muted">
            最近同步：{{ formatTime(worker?.last_sync_at) }}
          </span>
          <el-tag :type="workerMeta.type" effect="light" round>
            {{ workerMeta.text }}
          </el-tag>
          <el-divider direction="vertical" />
          <span class="current-user">{{ currentUser.username }}</span>
          <el-button
            type="danger"
            link
            :loading="loggingOut"
            @click="handleLogout"
          >
            退出登录
          </el-button>
        </div>
      </header>

      <div class="page-content">
        <el-alert
          v-if="['warning', 'danger'].includes(workerMeta.type)"
          :title="workerMeta.text + '：巡检数据可能不完整，请检查后台服务。'"
          :type="workerMeta.type === 'danger' ? 'error' : 'warning'"
          :closable="false"
          show-icon
          class="global-warning"
        />
        <router-view v-slot="{ Component }">
          <component :is="Component" :key="route.name" />
        </router-view>
      </div>
    </main>
  </div>
</template>
