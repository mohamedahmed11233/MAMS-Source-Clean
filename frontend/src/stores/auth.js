import { defineStore } from 'pinia'
import { api, setCsrfToken } from '../services/api'

export const useAuthStore = defineStore('auth', {
  state: () => ({ user: null, hydrated: false, busy: false, error: '', unavailable: false, restoring: null }),
  getters: { isAdministrator: state => state.user?.role === 'administrator' },
  actions: {
    clear() { this.user = null; this.hydrated = true; setCsrfToken(null) },
    async restore(force = false) {
      if (this.restoring) return this.restoring
      if (this.hydrated && !force) return this.user
      this.restoring = (async () => {
        this.unavailable = false
        try {
          const { data } = await api.get('auth/session/')
          this.user = data.user
          setCsrfToken(data.csrfToken)
          this.hydrated = true
          return this.user
        } catch {
          this.user = null
          this.unavailable = true
          return null
        } finally { this.restoring = null }
      })()
      return this.restoring
    },
    async login(username, password) {
      this.busy = true; this.error = ''
      try {
        const session = await api.get('auth/session/')
        setCsrfToken(session.data.csrfToken)
        const { data } = await api.post('auth/login/', { username, password })
        this.user = data.user
        setCsrfToken(data.csrfToken)
        this.hydrated = true; this.unavailable = false
      } catch (error) {
        this.error = error.response?.status === 400 ? 'اسم المستخدم أو كلمة المرور غير صحيحة.'
          : error.response?.status === 429 ? 'محاولات كثيرة. انتظر دقيقة ثم حاول مجددًا.'
          : error.response?.status === 403 ? 'تعذر التحقق من الجلسة. أعد المحاولة.'
          : 'تعذر الاتصال بالخادم. حاول مجددًا.'
        throw error
      } finally { this.busy = false }
    },
    async logout() {
      this.busy = true; this.error = ''
      try { await api.post('auth/logout/'); this.clear() }
      catch (error) {
        if (error.response?.data?.code === 'not_authenticated') { this.clear(); return }
        this.error = 'تعذر تسجيل الخروج. حاول مجددًا.'; throw error
      }
      finally { this.busy = false }
    },
  },
})
