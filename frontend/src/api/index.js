
import axios from 'axios'

const http = axios.create({
  baseURL: '/api',
  timeout: 15000
})

http.interceptors.response.use(
  response => response.data,
  error => {
    if (axios.isCancel(error)) return Promise.reject(error)
    const detail = error.response?.data?.detail
    const message = Array.isArray(detail)
      ? detail.map(item => item.msg).join('；')
      : typeof detail === 'string'
        ? detail
        : error.response
          ? `服务器请求失败 (${error.response.status})`
          : error.code === 'ECONNABORTED'
            ? '接口请求超时'
            : '无法连接后端服务'
    return Promise.reject(new Error(message))
  }
)

export const api = {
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
  workerStatus: signal => http.get('/worker/status', { signal })
}
