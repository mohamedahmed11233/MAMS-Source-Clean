import { createApp } from 'vue'
import { createPinia } from 'pinia'
import App from './App.vue'
import router from './router'
import './style.css'
import './pilot.css'
import { useAuthStore } from './stores/auth'
import { setSessionExpiredHandler } from './services/api'

const app = createApp(App)
const pinia = createPinia()
app.use(pinia).use(router)
setSessionExpiredHandler(() => {
  useAuthStore(pinia).clear()
  if (router.currentRoute.value.name !== 'login') {
    router.replace({ name: 'login', query: { redirect: router.currentRoute.value.fullPath } })
  }
})
await router.isReady()
app.mount('#app')
