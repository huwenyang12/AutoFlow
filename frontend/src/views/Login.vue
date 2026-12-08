
<script setup>
import { ref, reactive } from 'vue'
import { useRouter, useRoute } from 'vue-router'
import { login } from '../utils/auth'

const router = useRouter()
const route = useRoute()
const loading = ref(false)
const error = ref('')
const form = reactive({
  username: '',
  password: ''
})

async function submit() {
  if (loading.value) return
  error.value = ''

  if (!form.username.trim() || !form.password) {
    error.value = '请输入用户名和密码'
    return
  }

  loading.value = true
  try {
    await login({
      username: form.username.trim(),
      password: form.password
    })
    const allowed = ['/', '/runs', '/tasks', '/alerts', '/mails']
    const redirect = allowed.includes(route.query.redirect)
      ? route.query.redirect : '/'
    await router.replace(redirect)
    if (router.currentRoute.value.name === 'login') {
      error.value = '登录会话校验失败，请检查Cookie配置'
    }
  } catch (err) {
    error.value = err.message || '登录失败'
  } finally {
    form.password = ''
    loading.value = false
  }
}
</script>

<template>
  <div class="login-page">
    <div class="login-brand">
      <img class="brand-icon" src="/logo.png" alt="AutoFlow" />
      <h1>AutoFlow</h1>
      <p>自动化巡检管理平台</p>
    </div>

    <el-card class="login-card" shadow="never">
      <h2>用户登录</h2>
      <p class="muted">请输入您的运维管理账号</p>

      <el-alert
        v-if="error || route.query.reason === 'unavailable'"
        :title="error || '认证服务暂时不可用，请稍后重试'"
        type="error"
        :closable="false"
        show-icon
      />

      <el-form label-position="top" @submit.prevent="submit">
        <el-form-item label="用户名">
          <el-input
            v-model="form.username"
            placeholder="请输入用户名"
            autocomplete="username"
            maxlength="64"
            size="large"
          />
        </el-form-item>

        <el-form-item label="密码">
          <el-input
            v-model="form.password"
            type="password"
            show-password
            placeholder="请输入密码"
            autocomplete="current-password"
            maxlength="128"
            size="large"
          />
        </el-form-item>

        <el-button
          type="primary"
          native-type="submit"
          size="large"
          :loading="loading"
          class="login-button"
        >
          登 录
        </el-button>
      </el-form>
    </el-card>

    <div class="login-footer">
      AutoFlow · 内部运维管理系统
    </div>
  </div>
</template>
