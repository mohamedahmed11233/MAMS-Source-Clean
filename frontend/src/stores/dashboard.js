import { defineStore } from 'pinia'
import { api } from '../services/api'
import { useAuthStore } from './auth'

const section = () => ({ rows: [], loading: false, error: '' })
export const useDashboardStore = defineStore('dashboard', {
  state: () => ({ media: section(), projects: section(), notifications: section(), backups: section(), requests: {} }),
  actions: {
    clear() {
      for (const name of ['media', 'projects', 'notifications', 'backups']) {
        this.requests[name] = (this.requests[name] || 0) + 1
        this[name] = section()
      }
    },
    async loadPart(name, url, params = {}) {
      const auth = useAuthStore(), actor = auth.user
      const request = this.requests[name] = (this.requests[name] || 0) + 1
      this[name] = { rows: [], loading: true, error: '' }
      try {
        const { data } = await api.get(url, { params })
        if (this.requests[name] !== request || auth.user !== actor) return
        if (!Array.isArray(data.results)) throw new Error('Invalid page')
        this[name].rows = data.results
      } catch {
        if (this.requests[name] === request && auth.user === actor) this[name].error = 'تعذر تحميل البيانات. حاول مجددًا.'
      } finally {
        if (this.requests[name] === request) this[name].loading = false
      }
    },
    loadHeader() {
      return Promise.all([
        this.loadPart('notifications', 'notifications/'),
        ...(useAuthStore().isAdministrator ? [this.loadPart('backups', 'security/backups/')] : []),
      ])
    },
    loadContent() {
      return Promise.all([
        this.loadPart('media', 'assets/', { page_size: 7, ordering: 'newest' }),
        this.loadPart('projects', 'projects/'),
      ])
    },
  },
})
