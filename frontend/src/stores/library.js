import { defineStore } from 'pinia'
import { api } from '../services/api'

export const useLibraryStore = defineStore('library', {
  state: () => ({ assets: [], count: 0, next: null, previous: null, loading: false, error: '', sequence: 0 }),
  actions: {
    clear() { this.sequence++; this.assets = []; this.count = 0; this.next = null; this.previous = null; this.error = ''; this.loading = false },
    async load(params) {
      const sequence = ++this.sequence
      this.loading = true; this.error = ''; this.assets = []; this.count = 0; this.next = null; this.previous = null
      try {
        const { data } = await api.get('assets/', { params })
        if (sequence !== this.sequence) return
        this.assets = data.results; this.count = data.count; this.next = data.next; this.previous = data.previous
      } catch (error) {
        if (sequence !== this.sequence) return
        this.error = error.response?.status === 400 || error.response?.status === 404
          ? 'تحقق من مرشحات البحث ورقم الصفحة ثم أعد المحاولة.' : 'تعذر تحميل المكتبة. حاول مجددًا.'
      } finally { if (sequence === this.sequence) this.loading = false }
    },
  },
})
