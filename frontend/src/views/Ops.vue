<script setup>
import { computed, onMounted, onBeforeUnmount } from 'vue'
import { api } from '../api'
import { useRequest } from '../composables/useRequest'

const storage = useRequest()
const backup = useRequest()
const storageData = storage.data
const backupData = backup.data
const storageError = storage.error
const backupError = backup.error
const storageLoading = storage.loading
const backupLoading = backup.loading
const loading = computed(() => storageLoading.value || backupLoading.value)
const disk = computed(() => storageData.value?.disk)
const backupInfo = computed(() => backupData.value?.data)
const diskMeta = computed(() => {
  const levels = {
    normal: { text: '正常', type: 'success', color: '#16a34a' },
    warning: { text: '容量预警', type: 'warning', color: '#eab308' },
    danger: { text: '容量危险', type: 'danger', color: '#ea580c' },
    critical: { text: '容量临界', type: 'danger', color: '#dc2626' }
  }
  return levels[disk.value?.level] || {
    text: '未知', type: 'info', color: '#94a3b8'
  }
})

const backupMeta = computed(() => {
  const value = backupData.value
  if (backupError.value) return { text: '获取失败', type: 'danger' }
  if (!value || value.state === 'unavailable') {
    return { text: '暂不可用', type: 'info' }
  }
  if (value.state === 'stale') {
    return { text: '监控数据已过期', type: 'warning' }
  }
  const data = value.data
  if (data.service_state === 'activating' || data.service_state === 'active') {
    return { text: '备份执行中', type: 'primary' }
  }
  if (data.service_result !== 'success' || data.last_exit_code !== 0) {
    return { text: '备份执行异常', type: 'danger' }
  }
  if (!data.snapshot_count || !data.last_finished_at) {
    return { text: '尚无成功备份记录', type: 'warning' }
  }
  if (!data.timer_enabled || data.timer_state !== 'active') {
    return { text: '自动备份未启用或未运行', type: 'warning' }
  }
  const time = Date.parse(data.latest_snapshot?.time)
  if (!Number.isFinite(time) || Date.now() - time > 26 * 3600 * 1000) {
    return { text: '最新快照时间异常或过旧', type: 'warning' }
  }
  return { text: '最近备份成功', type: 'success' }
})

const folderRows = computed(() => {
  if (!storageData.value) return []
  const folders = storageData.value.folders
  return [
    { name: '原始邮件 EML', ...folders.emails },
    { name: '巡检报告 PDF', ...folders.reports },
    { name: '系统运行日志', ...folders.logs }
  ]
})

function formatBytes(value) {
  if (value === null || value === undefined) return '—'
  if (value >= 1024 ** 3) return `${(value / 1024 ** 3).toFixed(2)} GiB`
  if (value >= 1024 ** 2) return `${(value / 1024 ** 2).toFixed(2)} MiB`
  if (value >= 1024) return `${(value / 1024).toFixed(2)} KiB`
  return `${value} B`
}

function formatDate(value) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleString('zh-CN', {
    timeZone: 'Asia/Shanghai',
    hour12: false
  })
}

function load() {
  if (loading.value) return
  storage.run(signal => api.storageStatus(signal))
  backup.run(signal => api.backupStatus(signal))
}

let timer = null
onMounted(() => {
  load()
  timer = setInterval(load, 60000)
})
onBeforeUnmount(() => clearInterval(timer))
</script>

<template>
  <div class="ops-page">
    <div class="page-heading">
      <div>
        <h1>系统运维</h1>
        <p>监控磁盘容量、业务文件及自动备份运行状态</p>
      </div>
      <el-button :loading="loading" @click="load">
        刷新数据
      </el-button>
    </div>
    <el-alert
      v-if="storageError"
      :title="storageError"
      type="error"
      :closable="false"
      show-icon
    />
    <div class="stat-grid task-stats">
      <div class="stat-card">
        <div class="stat-label">磁盘使用率</div>
        <div class="stat-value" :style="{ color: diskMeta.color }">
          {{ disk ? `${disk.usage_percent}%` : '—' }}
        </div>
        <el-tag :type="diskMeta.type">{{ diskMeta.text }}</el-tag>
      </div>
      <div class="stat-card">
        <div class="stat-label">剩余磁盘容量</div>
        <div class="stat-value">{{ disk?.free_gib ?? '—' }} <small>GiB</small></div>
        <div class="muted">总容量 {{ disk?.total_gib ?? '—' }} GiB</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">备份仓库容量</div>
        <div class="stat-value">{{ formatBytes(backupInfo?.repository_bytes) }}</div>
        <div class="muted">Restic 增量备份</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">备份快照数量</div>
        <div class="stat-value">{{ backupInfo?.snapshot_count ?? '—' }}</div>
        <el-tag :type="backupMeta.type">{{ backupMeta.text }}</el-tag>
      </div>
    </div>
    <el-card shadow="never" v-loading="storageLoading">
      <template #header>
        <div class="section-heading">
          <strong>磁盘容量监控</strong>
          <span class="muted">
            更新于 {{ formatDate(storageData?.checked_at) }}
          </span>
        </div>
      </template>
      <template v-if="disk">
        <div class="rate-heading">
          <span>已使用 {{ disk.used_gib }} GiB / {{ disk.total_gib }} GiB</span>
          <strong>{{ disk.usage_percent }}%</strong>
        </div>
        <el-progress
          :percentage="disk.usage_percent"
          :color="diskMeta.color"
          :stroke-width="18"
          :show-text="false"
        />
        <div class="threshold-grid">
          <span><i style="background:#16a34a"></i>正常：低于60%</span>
          <span><i style="background:#eab308"></i>预警：60%起</span>
          <span><i style="background:#ea580c"></i>危险：75%起</span>
          <span><i style="background:#dc2626"></i>临界：85%起</span>
        </div>
        <p class="muted">默认剩余容量低于6 GiB时也会触发临界保护。</p>
      </template>
      <el-empty v-else description="暂无磁盘监控数据" />
    </el-card>
    <el-card shadow="never" v-loading="storageLoading">
      <template #header><strong>业务文件存储统计</strong></template>
      <el-table :data="folderRows" border stripe>
        <el-table-column prop="name" label="文件类型" min-width="150" />
        <el-table-column prop="file_count" label="文件数量" width="130" />
        <el-table-column label="存储容量" min-width="120">
          <template #default="{ row }">
            {{ formatBytes(row.size_bytes) }}
          </template>
        </el-table-column>
        <el-table-column label="目录状态" width="120">
          <template #default="{ row }">
            <el-tag :type="row.exists ? 'success' : 'info'">
              {{ row.exists ? '正常' : '不存在' }}
            </el-tag>
          </template>
        </el-table-column>
      </el-table>
      <p class="muted">
        业务文件合计：{{ formatBytes(storageData?.total_file_bytes) }}
        （仅统计本地文件逻辑大小）
      </p>
    </el-card>
    <el-card shadow="never" v-loading="backupLoading">
      <template #header>
        <div class="section-heading">
          <strong>备份运行状态</strong>
          <el-tag :type="backupMeta.type">{{ backupMeta.text }}</el-tag>
        </div>
      </template>
      <el-alert
        v-if="backupError"
        :title="backupError"
        type="error"
        :closable="false"
        show-icon
      />
      <el-alert
        v-else-if="backupData && backupData.state !== 'available'"
        :title="backupData.message"
        :type="backupData.state === 'stale' ? 'warning' : 'info'"
        :closable="false"
        show-icon
      />
      <el-descriptions v-if="backupInfo" :column="2" border>
        <el-descriptions-item label="备份方式">
          Restic 增量备份
        </el-descriptions-item>
        <el-descriptions-item label="快照数量">
          {{ backupInfo.snapshot_count }}
        </el-descriptions-item>
        <el-descriptions-item label="最新快照">
          {{ backupInfo.latest_snapshot?.id || '—' }}
        </el-descriptions-item>
        <el-descriptions-item label="快照创建时间">
          {{ formatDate(backupInfo.latest_snapshot?.time) }}
        </el-descriptions-item>
        <el-descriptions-item label="最近执行结果">
          {{ backupInfo.service_result }}
        </el-descriptions-item>
        <el-descriptions-item label="最近退出码">
          {{ backupInfo.last_exit_code }}
        </el-descriptions-item>
        <el-descriptions-item label="自动备份">
          {{ backupInfo.timer_enabled && backupInfo.timer_state === 'active' ? '已启用' : '未运行' }}
        </el-descriptions-item>
        <el-descriptions-item label="最近完成时间">
          {{ backupInfo.last_finished_at || '—' }}
        </el-descriptions-item>
        <el-descriptions-item label="下次备份时间">
          {{ backupInfo.next_run || '—' }}
        </el-descriptions-item>
        <el-descriptions-item label="监控采集时间">
          {{ formatDate(backupInfo.checked_at) }}
        </el-descriptions-item>
      </el-descriptions>
      <el-empty v-else description="暂无宿主机备份监控数据" />
      <p class="muted">
        宿主机每5分钟采集一次，页面每60秒刷新。当前仅支持只读监控。
      </p>
    </el-card>
  </div>
</template>

<style scoped>
.ops-page > .el-card {
  margin-bottom: 18px;
}
.threshold-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 18px;
  margin-top: 16px;
  font-size: 12px;
  color: #64748b;
}
.threshold-grid span {
  display: flex;
  align-items: center;
  gap: 6px;
}
.threshold-grid i {
  width: 9px;
  height: 9px;
  border-radius: 2px;
}
.el-descriptions {
  margin-top: 16px;
}
</style>
