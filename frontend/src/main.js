
import { createApp } from 'vue'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import 'element-plus/dist/index.css'
import './style.css'
import App from './App.vue'
import router from './router'
import { setUnauthorizedHandler } from './api'
import { clearSession } from './utils/auth'

setUnauthorizedHandler(() => {
  const route = router.currentRoute.value
  clearSession()
  if (route.name !== 'login') {
    router.replace({
      name: 'login',
      query: { redirect: route.path }
    }).catch(console.error)
  }
})

const app = createApp(App)
app.use(router)
app.use(ElementPlus, { locale: zhCn })

router.isReady().then(() => {
  app.mount('#app')
})
