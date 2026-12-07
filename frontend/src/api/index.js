
import axios from 'axios'

const http = axios.create({
  baseURL: '/api',
  timeout: 15000,
  headers: {
    'X-AutoFlow-CSRF': '1'
  }
})

let unauthorizedHandler = () => {}

export function setUnauthorizedHandler(handler) {
  unauthorizedHandler = handler
}

http.interceptors.response.use(
  response => response.data,
  error => {
    if (axios.isCancel(error)) return Promise.reject(error)

    const status = error.response?.status
    if (status === 401 && !error.config?.skipUnauthorized) {
      unauthorizedHandler()
    }

    const detail = error.response?.data?.detail
    const message = Array.isArray(detail)
      ? detail.map(item => item.msg).join('；')
      : typeof detail === 'string'
        ? detail
        : error.response
          ? `服务器请求失败 (${status})`
          : error.code === 'ECONNABORTED'
            ? '接口请求超时'
            : '无法连接后端服务'

    return Promise.reject(Object.assign(new Error(message), { status }))
  }
)

export const api = {
  login: data => http.post('/auth/login', data, { skipUnauthorized: true }),
  me: signal => http.get('/auth/me', { signal, skipUnauthorized: true }),
  logout: () => http.post('/auth/logout', null, { skipUnauthorized: true }),
  health: signal => http.get('/health', { signal }),
  overview: (params, signal) => http.get('/dashboard/overview', { params, signal }),
  matrix: (params, signal) => http.get('/dashboard/matrix', { params, signal }),
  trend: (params, signal) => http.get('/dashboard/trend', { params, signal }),
  tasks: signal => http.get('/tasks', { signal }),
  runs: (params, signal) => http.get('/runs', { params, signal }),
  run: (id, signal) => http.get(`/runs/${id}`, { signal }),
  mails: (params, signal) => http.get('/mails', { params, signal }),
  mail: (id, signal) => http.get(`/mails/${id}`, { signal }),
  alerts: (params, signal) => http.get('/alerts', { params, signal }),
  storageStatus: signal => http.get('/ops/storage', { signal }),
  backupStatus: signal => http.get('/ops/backup', { signal }),
  quality: (params, signal) => http.get('/dashboard/quality', { params, signal }),
  workerStatus: signal => http.get('/worker/status', { signal }),
  reportUrl: (mailId, index, download = false) =>
    `/api/mails/${mailId}/attachments/${index}${download ? '?download=true' : ''}`
}
