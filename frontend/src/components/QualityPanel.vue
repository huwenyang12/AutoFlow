<script setup>
import { ref, computed, watch } from 'vue'
import { api } from '../api'
import { useRequest } from '../composables/useRequest'
import { today } from '../utils/inspection'

const dateRange = ref([today(), today()])
const { data, loading, error, run } = useRequest()

function formatRate(value) {
  return value == null ? '—' : `${value.toFixed(2)}%`
}

function formatDuration(value) {
  if (value == null) return '—'
  const seconds = Math.round(value)
  const h = Math.floor(seconds / 3600)
  const m = Math.floor(seconds % 3600 / 60)
  const s = seconds % 60
  return `${h ? h + 'h ' : ''}${m}m ${s}s`
}

const cards = computed(() => {
  const value = data.value || {}
  return [
    {
      label: '首次结果成功率',
      value: formatRate(value.first_success_rate),
      hint: `${value.first_success ?? '—'} / ${value.first_result_count ?? '—'} 次明确结果`,
      color: '#2563eb'
    },
    {
      label: '最终计划成功率',
      value: formatRate(value.final_success_rate),
      hint: `${value.final_success ?? '—'} / ${value.total_runs ?? '—'} 次计划`,
      color: '#16a34a'
    },
    {
      label: '首次失败计划',
      value: value.first_failed ?? '—',
      hint: '首次收到失败通知',
      color: '#dc2626'
    },
    {
      label: '失败后恢复',
      value: value.recovered ?? '—',
      hint: `恢复率 ${formatRate(value.recovery_rate)}`,
      color: '#16a34a'
    },
    {
      label: '超窗补跑匹配',
      value: value.retry_matched ?? '—',
      hint: '已关联的补跑计划数',
      color: '#2563eb'
    },
    {
      label: '平均恢复耗时',
      value: formatDuration(value.avg_recovery_seconds),
      hint: '首次失败至首次成功',
      color: '#2563eb'
    }
  ]
})

const distribution = computed(() => {
  const value = data.value
  if (!value) return []
  const total = value.total_runs
  return [
    { label: '首次成功', count: value.first_success, color: '#16a34a' },
    { label: '首次失败', count: value.first_failed, color: '#dc2626' },
    { label: '结果歧义', count: value.first_ambiguous, color: '#eab308' },
    { label: '尚无关联结果', count: value.no_feedback, color: '#94a3b8' }
  ].map(item => ({
    ...item,
    rate: total ? item.count / total * 100 : 0
  }))
})

function setRange(days) {
  const end = today()
  const start = new Date(`${end}T00:00:00Z`)
  start.setUTCDate(start.getUTCDate() - days + 1)
  dateRange.value = [
    start.toISOString().slice(0, 10),
    end
  ]
}

function load() {
  if (!dateRange.value?.length) return
  const [start_date, end_date] = dateRange.value
  if (!start_date || !end_date) return
  return run(signal => api.quality({
    start_date, end_date
  }, signal))
}

watch(dateRange, load, { immediate: true })
</script>

<template>
  <el-card shadow="never" class="quality-panel" v-loading="loading">
    <template #header>
      <div class="section-heading">
        <strong>运维质量分析</strong>
        <el-button size="small" :loading="loading" @click="load">
          刷新统计
        </el-button>
      </div>
    </template>
    <div class="quality-toolbar">
      <el-date-picker
        v-model="dateRange"
        type="daterange"
        value-format="YYYY-MM-DD"
        range-separator="至"
        start-placeholder="开始日期"
        end-placeholder="结束日期"
        :clearable="false"
      />
      <el-button-group>
        <el-button @click="setRange(1)">今日</el-button>
        <el-button @click="setRange(7)">近7日</el-button>
        <el-button @click="setRange(30)">近30日</el-button>
      </el-button-group>
    </div>
    <el-alert
      v-if="error"
      :title="error"
      type="error"
      :closable="false"
      show-icon
    />
    <template v-else-if="data && data.total_runs">
      <div class="stat-grid quality-grid">
        <div v-for="card in cards" :key="card.label" class="stat-card">
          <div class="stat-label">{{ card.label }}</div>
          <div class="stat-value" :style="{ color: card.color }">
            {{ card.value }}
          </div>
          <div class="muted">{{ card.hint }}</div>
        </div>
      </div>
      <div class="quality-distribution">
        <div class="section-heading">
          <strong>首次结果分布</strong>
          <span class="muted">共 {{ data.total_runs }} 次计划</span>
        </div>
        <div class="distribution-bar">
          <el-tooltip
            v-for="item in distribution.filter(item => item.count > 0)"
            :key="item.label"
            :content="`${item.label}：${item.count} 次`"
          >
            <div
              :style="{
                width: `${item.rate}%`,
                background: item.color
              }"
            />
          </el-tooltip>
        </div>
        <div class="distribution-legend">
          <div v-for="item in distribution" :key="item.label">
            <i :style="{ background: item.color }"></i>
            <span>{{ item.label }}：{{ item.count }} 次</span>
            <span class="muted">({{ item.rate.toFixed(2) }}%)</span>
          </div>
        </div>
      </div>
      <p class="muted">
        首次结果成功率仅统计首次结果明确的计划；
        最终计划成功率以全部计划为分母，包含尚未执行及等待反馈的计划。
      </p>
      <p class="muted">
        恢复耗时根据关联邮件时间计算，不代表实际人工处理工时。
      </p>
    </template>
    <el-empty v-else-if="!loading" description="所选日期范围暂无巡检记录" />
  </el-card>
</template>

<style scoped>
.quality-toolbar {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 12px;
  margin-bottom: 18px;
}
.quality-grid {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}
.quality-grid .stat-value {
  font-size: 26px;
  overflow-wrap: anywhere;
}
.quality-distribution {
  margin-top: 24px;
}
.distribution-bar {
  display: flex;
  height: 22px;
  margin: 14px 0;
  border-radius: 6px;
  overflow: hidden;
  background: #f1f5f9;
}
.distribution-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  font-size: 13px;
}
.distribution-legend > div {
  display: flex;
  align-items: center;
  gap: 6px;
}
.distribution-legend i {
  width: 10px;
  height: 10px;
  border-radius: 2px;
}
@media (max-width: 760px) {
  .quality-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
