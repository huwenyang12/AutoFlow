
<script setup>
import { computed, onMounted } from 'vue'
import { api } from '../api'
import { useRequest } from '../composables/useRequest'
import { clockTime } from '../utils/inspection'

const { data, loading, error, run } = useRequest()

const tasks = computed(() => data.value || [])
const enabledCount = computed(() => tasks.value.filter(item => item.enabled).length)
const scheduleCount = computed(() =>
  tasks.value.filter(item => item.enabled)
    .reduce((total, item) => total + item.schedules.length, 0)
)
const machineCount = computed(() =>
  new Set(tasks.value.filter(item => item.enabled)
    .map(item => item.machine_name)).size
)

function load() {
  run(signal => api.tasks(signal))
}

onMounted(load)
</script>

<template>
  <div>
    <div class="page-heading">
      <div>
        <h1>任务配置</h1>
        <p>管理巡检任务及每日执行计划</p>
      </div>
      <el-button :loading="loading" @click="load">刷新数据</el-button>
    </div>

    <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon />

    <div class="stat-grid task-stats">
      <div class="stat-card">
        <div class="stat-label">已配置任务</div>
        <div class="stat-value">{{ data ? tasks.length : '—' }}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">已启用任务</div>
        <div class="stat-value">{{ data ? enabledCount : '—' }}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">每日执行次数</div>
        <div class="stat-value">{{ data ? scheduleCount : '—' }}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">执行机器</div>
        <div class="stat-value">{{ data ? machineCount : '—' }}</div>
      </div>
    </div>

    <el-card shadow="never">
      <template #header><strong>巡检任务配置列表</strong></template>
      <el-table v-loading="loading" :data="tasks" border stripe row-key="id">
        <el-table-column prop="id" label="ID" width="65" />
        <el-table-column prop="task_name" label="巡检任务" min-width="255" />
        <el-table-column prop="machine_name" label="执行机器" width="130" />
        <el-table-column label="每日执行时间" min-width="270">
          <template #default="{ row }">
            <div class="schedule-tags">
              <el-tooltip
                v-for="item in row.schedules"
                :key="item.id"
                :content="`超时阈值：${item.timeout_minutes} 分钟`"
              >
                <el-tag type="primary" effect="plain">
                  {{ clockTime(item.scheduled_time) }}
                </el-tag>
              </el-tooltip>
            </div>
          </template>
        </el-table-column>
        <el-table-column label="任务状态" width="100">
          <template #default="{ row }">
            <el-tag :type="row.enabled ? 'success' : 'info'">
              {{ row.enabled ? '已启用' : '已停用' }}
            </el-tag>
          </template>
        </el-table-column>
      </el-table>
      <p class="muted">当前页面为只读配置展示，不会修改实际生产机器的巡检计划。</p>
    </el-card>
  </div>
</template>
