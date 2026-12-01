
<script setup>
import { ref, reactive, computed, watch } from 'vue'
import { api } from '../api'
import { useRequest } from '../composables/useRequest'
import { STATUS, today, formatTime } from '../utils/inspection'
import StatusTag from '../components/StatusTag.vue'
import DetailDrawer from '../components/DetailDrawer.vue'

const props = defineProps({
  kind: { type: String, required: true }
})

const configs = {
  runs: { title: '巡检记录', description: '查询历史巡检结果及执行详情' },
  alerts: { title: '异常监控', description: '查询巡检失败、超时及恢复记录' },
  mails: { title: '邮件管理', description: '查询已采集邮件及批次匹配情况' }
}

const config = computed(() => configs[props.kind])
const page = ref(1)
const pageSize = ref(20)
const drawerOpen = ref(false)
const detailId = ref(null)
const detailKind = ref('run')

const filters = reactive({
  dates: [today(), today()],
  status: '',
  keyword: '',
  matched: '',
  active: 'true'
})

const { data, loading, error, run } = useRequest()

const statusOptions = computed(() => {
  const keys = props.kind === 'runs'
    ? Object.keys(STATUS)
    : props.kind === 'alerts'
      ? ['failed', 'timeout']
      : ['success', 'failed']
  return keys.map(key => ({
    value: key,
    label: STATUS[key].label
  }))
})

function buildParams() {
  const params = {}

  if (props.kind === 'alerts') {
    params.active = filters.active === 'true'
    if (filters.status) params.kind = filters.status
  } else {
    params.start_date = filters.dates?.[0] || today()
    params.end_date = filters.dates?.[1] || today()
    if (filters.keyword.trim()) params.keyword = filters.keyword.trim()
    if (filters.status) params.status = filters.status

    if (props.kind === 'mails' && filters.matched !== '') {
      params.matched = filters.matched === 'true'
    }
  }

  return params
}

const applied = ref(buildParams())

function load() {
  const params = {
    ...applied.value,
    page: page.value,
    page_size: pageSize.value
  }
  return run(signal => api[props.kind](params, signal))
}

function search() {
  applied.value = buildParams()
  if (page.value === 1) load()
  else page.value = 1
}

function reset() {
  Object.assign(filters, {
    dates: [today(), today()],
    status: '',
    keyword: '',
    matched: '',
    active: 'true'
  })
  search()
}

function showDetail(row) {
  detailKind.value = props.kind === 'mails' ? 'mail' : 'run'
  detailId.value = props.kind === 'alerts' ? row.run_id : row.id
  drawerOpen.value = true
}

watch(pageSize, () => {
  page.value = 1
}, { flush: 'sync' })

watch([page, pageSize], load, { immediate: true })
</script>

<template>
  <div>
    <div class="page-heading">
      <div>
        <h1>{{ config.title }}</h1>
        <p>{{ config.description }}</p>
      </div>
      <el-button :loading="loading" @click="load">刷新数据</el-button>
    </div>

    <el-card shadow="never" class="filter-card">
      <el-form inline @submit.prevent="search">
        <el-form-item v-if="kind !== 'alerts'" label="日期范围">
          <el-date-picker
            v-model="filters.dates"
            type="daterange"
            value-format="YYYY-MM-DD"
            range-separator="至"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            :clearable="false"
          />
        </el-form-item>

        <el-form-item v-if="kind !== 'alerts'" label="任务名称">
          <el-input
            v-model="filters.keyword"
            placeholder="输入任务关键词"
            maxlength="150"
            clearable
            style="width: 190px"
          />
        </el-form-item>

        <el-form-item :label="kind === 'alerts' ? '告警类型' : '执行状态'">
          <el-select v-model="filters.status" style="width: 150px" placeholder="全部状态">
            <el-option label="全部状态" value="" />
            <el-option
              v-for="item in statusOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </el-select>
        </el-form-item>

        <el-form-item v-if="kind === 'alerts'" label="恢复状态">
          <el-select v-model="filters.active" style="width: 135px">
            <el-option label="未恢复" value="true" />
            <el-option label="已恢复" value="false" />
          </el-select>
        </el-form-item>

        <el-form-item v-if="kind === 'mails'" label="匹配状态">
          <el-select v-model="filters.matched" style="width: 135px" placeholder="全部">
            <el-option label="全部" value="" />
            <el-option label="已匹配" value="true" />
            <el-option label="未匹配" value="false" />
          </el-select>
        </el-form-item>

        <el-form-item>
          <el-button type="primary" native-type="submit">查询</el-button>
          <el-button @click="reset">重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon />

    <el-card shadow="never" class="records-card">
      <template #header>
        <div class="section-heading">
          <strong>{{ config.title }}列表</strong>
          <span class="muted">共 {{ data?.total ?? '—' }} 条记录</span>
        </div>
      </template>

      <el-table v-loading="loading" :data="data?.items || []" stripe border row-key="id">
        <el-table-column prop="id" label="ID" width="75" />
        <el-table-column prop="task_name" label="巡检任务" min-width="235" show-overflow-tooltip />

        <template v-if="kind === 'runs'">
          <el-table-column prop="machine_name" label="执行机器" width="120" />
          <el-table-column label="计划时间" width="175">
            <template #default="{ row }">{{ formatTime(row.planned_at) }}</template>
          </el-table-column>
          <el-table-column label="反馈时间" width="175">
            <template #default="{ row }">{{ formatTime(row.result_at) }}</template>
          </el-table-column>
          <el-table-column label="执行状态" width="125">
            <template #default="{ row }"><StatusTag :status="row.status" /></template>
          </el-table-column>
          <el-table-column prop="error_message" label="异常信息" min-width="160" show-overflow-tooltip />
        </template>

        <template v-if="kind === 'alerts'">
          <el-table-column label="告警类型" width="130">
            <template #default="{ row }"><StatusTag :status="row.kind" /></template>
          </el-table-column>
          <el-table-column label="计划时间" width="175">
            <template #default="{ row }">{{ formatTime(row.planned_at) }}</template>
          </el-table-column>
          <el-table-column label="发现时间" width="175">
            <template #default="{ row }">{{ formatTime(row.detected_at) }}</template>
          </el-table-column>
          <el-table-column label="恢复状态" width="110">
            <template #default="{ row }">
              <el-tag :type="row.resolved_at ? 'success' : 'danger'">
                {{ row.resolved_at ? '已恢复' : '未恢复' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="恢复时间" width="175">
            <template #default="{ row }">{{ formatTime(row.resolved_at) }}</template>
          </el-table-column>
        </template>

        <template v-if="kind === 'mails'">
          <el-table-column prop="subject" label="邮件标题" min-width="240" show-overflow-tooltip />
          <el-table-column label="邮件时间" width="175">
            <template #default="{ row }">{{ formatTime(row.mail_time) }}</template>
          </el-table-column>
          <el-table-column label="执行状态" width="115">
            <template #default="{ row }"><StatusTag :status="row.status" /></template>
          </el-table-column>
          <el-table-column label="匹配状态" width="110">
            <template #default="{ row }">
              <el-tag :type="row.run_id ? 'success' : 'warning'">
                {{ row.run_id ? '已匹配' : '未匹配' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="match_reason" label="匹配结果" min-width="120" />
        </template>

        <el-table-column label="操作" width="85" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link @click="showDetail(row)">详情</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div v-if="data" class="pagination">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="pageSize"
          :page-sizes="[10, 20, 50, 100]"
          :total="data.total"
          layout="total, sizes, prev, pager, next"
          background
        />
      </div>
    </el-card>

    <DetailDrawer v-model="drawerOpen" :kind="detailKind" :id="detailId" />
  </div>
</template>
