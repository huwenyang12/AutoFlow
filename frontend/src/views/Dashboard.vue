
<script setup>
import { ref, computed, watch, onMounted, onBeforeUnmount } from 'vue'
import { api } from '../api'
import { useRequest } from '../composables/useRequest'
import { STATUS, today, shortTime, formatRate, periodRuns } from '../utils/inspection'
import StatusTag from '../components/StatusTag.vue'
import ChartPanel from '../components/ChartPanel.vue'
import DetailDrawer from '../components/DetailDrawer.vue'
import QualityPanel from '../components/QualityPanel.vue'

const selectedDate = ref(today())
const days = ref(7)
const drawerOpen = ref(false)
const selectedRun = ref(null)
const { data, loading, error, updatedAt, run } = useRequest()
let timer = null

const periods = [
  { key: 'morning', label: '上午' },
  { key: 'noon', label: '中午' },
  { key: 'afternoon', label: '下午' }
]

const overview = computed(() => data.value?.overview)
const matrix = computed(() => data.value?.matrix?.items || [])
const trend = computed(() => data.value?.trend || [])

const cards = computed(() => {
  const value = overview.value || {}
  return [
    { label: '计划巡检', value: value.total, color: '#2563eb', hint: `${value.total_tasks ?? 0} 项巡检任务` },
    { label: '执行成功', value: value.success, color: STATUS.success.color, hint: '已收到成功报告' },
    { label: '执行失败', value: value.failed, color: STATUS.failed.color, hint: '当前最终结果为失败' },
    { label: '超时未反馈', value: value.timeout, color: STATUS.timeout.color, hint: '超过预期完成时间' },
    { label: '等待结果', value: value.waiting, color: STATUS.waiting.color, hint: '已到计划执行时间' },
    { label: '待执行', value: value.pending, color: STATUS.pending.color, hint: '尚未到计划时间' }
  ]
})

const pieOption = computed(() => ({
  tooltip: { trigger: 'item', formatter: '{b}: {c} 次 ({d}%)' },
  legend: { bottom: 0, left: 'center' },
  series: [{
    type: 'pie',
    radius: ['45%', '70%'],
    center: ['50%', '43%'],
    label: { show: false },
    data: Object.entries(STATUS).map(([key, meta]) => ({
      name: meta.label,
      value: overview.value?.[key] ?? 0,
      itemStyle: { color: meta.color }
    }))
  }],
  graphic: [{
    type: 'text',
    left: 'center',
    top: '38%',
    style: {
      text: `${overview.value?.total ?? 0} 次`,
      fontSize: 22,
      fontWeight: 'bold',
      fill: '#334155'
    }
  }]
}))

const trendOption = computed(() => ({
  tooltip: { trigger: 'axis' },
  legend: { top: 0 },
  grid: { left: 45, right: 20, top: 45, bottom: 35 },
  xAxis: {
    type: 'category',
    data: trend.value.map(item => item.date.slice(5))
  },
  yAxis: { type: 'value', minInterval: 1 },
  series: ['success', 'failed', 'timeout'].map(key => ({
    name: STATUS[key].label,
    type: 'bar',
    stack: 'inspection',
    itemStyle: { color: STATUS[key].color },
    data: trend.value.map(item => item.total ? item[key] : null)
  }))
}))

function refresh(keep = false) {
  const date = selectedDate.value || today()
  const count = days.value
  return run(async signal => {
    const [overview, matrix, trend] = await Promise.all([
      api.overview({ date }, signal),
      api.matrix({ date }, signal),
      api.trend({ days: count, end_date: date }, signal)
    ])
    return { overview, matrix, trend }
  }, keep)
}

function openRun(id) {
  selectedRun.value = id
  drawerOpen.value = true
}

function goToday() {
  if (selectedDate.value === today()) refresh(true)
  else selectedDate.value = today()
}

watch([selectedDate, days], () => refresh(), { immediate: true })

onMounted(() => {
  timer = setInterval(() => {
    if (!loading.value) refresh(true)
  }, 30000)
})

onBeforeUnmount(() => clearInterval(timer))
</script>

<template>
  <div class="dashboard">
    <div class="page-heading">
      <div>
        <h1>巡检总览</h1>
        <p>每日自动化巡检任务运行情况</p>
      </div>
      <div class="toolbar">
        <el-date-picker
          v-model="selectedDate"
          type="date"
          value-format="YYYY-MM-DD"
          :clearable="false"
        />
        <el-button @click="goToday">今天</el-button>
        <el-button type="primary" :loading="loading" @click="refresh(true)">刷新数据</el-button>
      </div>
    </div>

    <el-alert
      v-if="error"
      :title="error + (data ? '，当前显示上一次成功加载的数据。' : '')"
      type="error"
      :closable="false"
      show-icon
    />

    <div v-loading="loading && !data" class="dashboard-body">
      <template v-if="overview">
        <el-alert
          v-if="overview.total === 0"
          title="该日期尚未生成巡检计划或没有历史记录。"
          type="info"
          :closable="false"
          show-icon
        />

        <div class="stat-grid">
          <div v-for="card in cards" :key="card.label" class="stat-card">
            <div class="stat-label">{{ card.label }}</div>
            <div class="stat-value" :style="{ color: card.color }">
              {{ card.value ?? '—' }}
              <small>次</small>
            </div>
            <div class="muted">{{ card.hint }}</div>
          </div>
        </div>

        <el-card shadow="never">
          <div class="rate-grid">
            <div>
              <div class="rate-heading">
                <span>结果反馈率</span>
                <strong>{{ formatRate(overview.completion_rate) }}</strong>
              </div>
              <el-progress :percentage="overview.completion_rate ?? 0" :show-text="false" />
            </div>
            <div>
              <div class="rate-heading">
                <span>已反馈成功率</span>
                <strong>{{ formatRate(overview.success_rate) }}</strong>
              </div>
              <el-progress
                :percentage="overview.success_rate ?? 0"
                color="#16a34a"
                :show-text="false"
              />
            </div>
          </div>
        </el-card>

        <QualityPanel />

        <el-card shadow="never">
          <template #header>
            <div class="section-heading">
              <strong>巡检任务状态矩阵</strong>
              <span class="muted">{{ overview.total_tasks }} 项任务 · {{ overview.total }} 次计划</span>
            </div>
          </template>

          <el-table :data="matrix" row-key="task_id" border>
            <el-table-column prop="task_name" label="巡检任务" min-width="255" />
            <el-table-column prop="machine_name" label="执行机器" width="120" />
            <el-table-column
              v-for="period in periods"
              :key="period.key"
              :label="period.label"
              min-width="125"
              align="center"
            >
              <template #default="{ row }">
                <div class="matrix-cell">
                  <button
                    v-for="item in periodRuns(row.runs, period.key)"
                    :key="item.id"
                    :class="['run-cell', `run-${item.status}`]"
                    @click="openRun(item.id)"
                  >
                    <span>{{ shortTime(item.planned_at) }}</span>
                    <StatusTag :status="item.status" />
                  </button>
                  <span v-if="!periodRuns(row.runs, period.key).length" class="muted">—</span>
                </div>
              </template>
            </el-table-column>
          </el-table>
        </el-card>

        <div class="charts-grid">
          <el-card shadow="never">
            <template #header><strong>巡检状态分布</strong></template>
            <ChartPanel v-if="overview.total" :option="pieOption" />
            <el-empty v-else description="暂无巡检数据" />
          </el-card>

          <el-card shadow="never">
            <template #header>
              <div class="section-heading">
                <strong>历史巡检趋势</strong>
                <el-select v-model="days" style="width: 100px">
                  <el-option label="近7日" :value="7" />
                  <el-option label="近30日" :value="30" />
                  <el-option label="近90日" :value="90" />
                </el-select>
              </div>
            </template>
            <ChartPanel :option="trendOption" />
          </el-card>
        </div>
      </template>

      <el-empty v-else-if="!loading && !error" description="暂无数据" />
      <p v-if="updatedAt" class="muted refresh-info">
        最近刷新：{{ updatedAt.toLocaleTimeString('zh-CN', { timeZone: 'Asia/Shanghai', hour12: false }) }}
        · 每30秒自动刷新
      </p>
    </div>

    <DetailDrawer v-model="drawerOpen" kind="run" :id="selectedRun" />
  </div>
</template>
