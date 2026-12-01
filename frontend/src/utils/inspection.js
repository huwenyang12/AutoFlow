
export const STATUS = {
  success: { label: '执行成功', type: 'success', color: '#16a34a' },
  failed: { label: '执行失败', type: 'danger', color: '#dc2626' },
  timeout: { label: '超时未反馈', type: 'warning', color: '#d97706' },
  waiting: { label: '等待结果', type: 'primary', color: '#2563eb' },
  pending: { label: '待执行', type: 'info', color: '#64748b' }
}

export function statusMeta(status) {
  return STATUS[status] || {
    label: status || '未知状态',
    type: 'info',
    color: '#64748b'
  }
}

export function today() {
  return new Date(Date.now() + 8 * 3600000).toISOString().slice(0, 10)
}

export function formatTime(value) {
  return value ? String(value).replace('T', ' ').slice(0, 19) : '—'
}

export function shortTime(value) {
  return value ? String(value).slice(11, 16) : '—'
}

export function clockTime(value) {
  return value ? String(value).slice(0, 5) : '—'
}

export function formatRate(value) {
  return value == null ? '—' : `${value}%`
}

export function periodRuns(runs, period) {
  return runs.filter(run => {
    const clock = shortTime(run.planned_at)
    if (period === 'morning') return clock < '11:00'
    if (period === 'noon') return clock >= '11:00' && clock < '14:00'
    return clock >= '14:00'
  })
}
