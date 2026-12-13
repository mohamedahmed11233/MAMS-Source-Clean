import { defineStore } from 'pinia'
import { api } from '../services/api'

export const useHealthStore = defineStore('health', {
  state: () => ({ checks: null, live: null, loading: false, error: '', checkedAt: null }),
  actions: {
    async refresh() {
      if (this.loading) return
      this.loading = true
      this.error = ''
      this.checks = null
      this.live = null
      this.checkedAt = null
      try {
        const [liveness, readiness] = await Promise.allSettled([
          api.get('health/live/'),
          api.get('health/ready/', { validateStatus: status => status === 200 || status === 503 }),
        ])
        this.live = liveness.status === 'fulfilled' && liveness.value.data?.status === 'ok' ? 'ok' : 'unavailable'
        if (readiness.status === 'rejected') throw readiness.reason
        const { data } = readiness.value
        if (!['ok', 'degraded'].includes(data?.status) || !data?.checks ||
            !['ok', 'unavailable'].includes(data.checks.database) ||
            !['ok', 'unavailable'].includes(data.checks.redis)) throw new Error('Invalid health response')
        this.checks = data.checks
        this.checkedAt = new Date().toISOString()
      } catch {
        this.error = 'تعذر الاتصال بالخادم. تحقق من تشغيل الخدمات ثم أعد المحاولة.'
      } finally {
        this.loading = false
      }
    },
  },
})
