
import { shallowRef } from 'vue'
import { api } from '../api'

export const currentUser = shallowRef(null)

export async function login(data) {
  const user = await api.login(data)
  currentUser.value = user
  return user
}

export async function checkSession() {
  const user = await api.me()
  currentUser.value = user
  return user
}

export function clearSession() {
  currentUser.value = null
}

export async function logout() {
  await api.logout()
  clearSession()
}
