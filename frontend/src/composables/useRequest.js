
import { ref, shallowRef, onScopeDispose } from 'vue'

export function useRequest() {
  const data = shallowRef(null)
  const loading = ref(false)
  const error = ref('')
  const updatedAt = ref(null)
  let controller = null

  function cancel() {
    controller?.abort()
    controller = null
    loading.value = false
  }

  async function run(request, keep = false) {
    cancel()
    const current = new AbortController()
    controller = current
    loading.value = true
    error.value = ''

    if (!keep) {
      data.value = null
      updatedAt.value = null
    }

    try {
      const result = await request(current.signal)
      if (controller !== current) return
      data.value = result
      updatedAt.value = new Date()
    } catch (err) {
      if (controller === current && !current.signal.aborted) {
        error.value = err.message || '请求失败'
      }
    } finally {
      if (controller === current) {
        loading.value = false
        controller = null
      }
    }
  }

  onScopeDispose(cancel)
  return { data, loading, error, updatedAt, run, cancel }
}
