
<script setup>
import { ref, watch, computed } from 'vue'
import { api } from '../api'
import { useRequest } from '../composables/useRequest'
import { formatTime } from '../utils/inspection'
import StatusTag from './StatusTag.vue'

const props = defineProps({
  modelValue: Boolean,
  kind: { type: String, default: 'run' },
  id: Number
})
const emit = defineEmits(['update:modelValue'])

const {
  data: detail, loading, error,
  run: loadDetail, cancel
} = useRequest()

const {
  data: mail, loading: mailLoading, error: mailError,
  run: loadMail, cancel: cancelMail
} = useRequest()

const selectedMail = ref(null)
const mailDetail = computed(() =>
  props.kind === 'mail' ? detail.value : mail.value
)

watch(() => [props.modelValue, props.kind, props.id], ([open, kind, id]) => {
  cancelMail()
  selectedMail.value = null
  if (!open || !id) {
    cancel()
    return
  }
  loadDetail(signal => kind === 'mail'
    ? api.mail(id, signal)
    : api.run(id, signal))
}, { immediate: true })

function showMail(id) {
  selectedMail.value = id
  loadMail(signal => api.mail(id, signal))
}
</script>

<template>
  <el-drawer
    :model-value="modelValue"
    @update:model-value="emit('update:modelValue', $event)"
    :title="kind === 'run' ? '巡检执行详情' : '邮件详情'"
    size="min(720px, 95vw)"
  >
    <div v-loading="loading" class="detail-content">
      <el-alert v-if="error" :title="error" type="error" :closable="false" />

      <template v-if="detail && kind === 'run'">
        <h3>{{ detail.task_name }}</h3>
        <el-descriptions :column="1" border>
          <el-descriptions-item label="执行状态">
            <StatusTag :status="detail.status" />
          </el-descriptions-item>
          <el-descriptions-item label="执行机器">{{ detail.machine_name }}</el-descriptions-item>
          <el-descriptions-item label="计划时间">{{ formatTime(detail.planned_at) }}</el-descriptions-item>
          <el-descriptions-item label="反馈时间">{{ formatTime(detail.result_at) }}</el-descriptions-item>
          <el-descriptions-item label="超时阈值">{{ detail.timeout_minutes }} 分钟</el-descriptions-item>
          <el-descriptions-item label="异常信息">{{ detail.error_message || '—' }}</el-descriptions-item>
        </el-descriptions>

        <h3>关联邮件记录</h3>
        <el-table :data="detail.mails" stripe>
          <el-table-column prop="subject" label="邮件标题" min-width="200" show-overflow-tooltip />
          <el-table-column label="状态" width="110">
            <template #default="{ row }">
              <StatusTag :status="row.status" />
            </template>
          </el-table-column>
          <el-table-column label="操作" width="75">
            <template #default="{ row }">
              <el-button link type="primary" @click="showMail(row.id)">查看</el-button>
            </template>
          </el-table-column>
        </el-table>
      </template>

      <section v-if="kind === 'mail' || selectedMail" v-loading="mailLoading">
        <el-alert v-if="mailError" :title="mailError" type="error" :closable="false" />

        <template v-if="mailDetail">
          <h3>{{ mailDetail.subject }}</h3>
          <el-descriptions :column="1" border>
            <el-descriptions-item label="发件人">{{ mailDetail.sender }}</el-descriptions-item>
            <el-descriptions-item label="邮件时间">{{ formatTime(mailDetail.mail_time) }}</el-descriptions-item>
            <el-descriptions-item label="邮件状态">
              <StatusTag :status="mailDetail.status" />
            </el-descriptions-item>
            <el-descriptions-item label="匹配结果">{{ mailDetail.match_reason }}</el-descriptions-item>
            <el-descriptions-item label="异常信息">{{ mailDetail.error_message || '—' }}</el-descriptions-item>
          </el-descriptions>

          <h3>邮件正文</h3>
          <pre class="mail-body">{{ mailDetail.body_text || '无正文' }}</pre>

          <h3>巡检报告附件</h3>
          <el-table :data="mailDetail.attachments" border>
            <el-table-column
              prop="filename"
              label="文件名称"
              min-width="220"
              show-overflow-tooltip
            />
            <el-table-column label="文件大小" width="100">
              <template #default="{ row }">
                {{ (row.size / 1024).toFixed(1) }} KB
              </template>
            </el-table-column>
            <el-table-column label="操作" width="125">
              <template #default="{ $index }">
                <div class="attachment-actions">
                  <el-link
                    type="primary"
                    :href="api.reportUrl(mailDetail.id, $index)"
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    预览
                  </el-link>
                  <el-link
                    type="success"
                    :href="api.reportUrl(mailDetail.id, $index, true)"
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    下载
                  </el-link>
                </div>
              </template>
            </el-table-column>
          </el-table>
          <p class="muted">当前版本仅展示附件信息，暂未开放文件下载。</p>
        </template>
      </section>
    </div>
  </el-drawer>
</template>
