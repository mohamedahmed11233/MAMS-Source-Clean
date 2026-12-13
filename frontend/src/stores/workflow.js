import { defineStore } from 'pinia'
import { api } from '../services/api'
import { workflowError } from '../services/workflow'

export const useWorkflowStore = defineStore('workflow', {
  state: () => ({ project: null, summary: null, versions: [], deliveries: [], activities: [], occurrences: [], pages: {}, loading: false, busy: false, error: '', actionError: '', sequence: 0, currentId: null, currentQuery: {} }),
  actions: {
    clear() { this.sequence++; this.project = null; this.summary = null; this.versions = []; this.deliveries = []; this.activities = []; this.occurrences = []; this.pages = {}; this.loading = false; this.error = ''; this.actionError = '' },
    async load(id, query = {}) {
      const sequence = ++this.sequence
      this.currentId = id; this.currentQuery = { ...query }; this.loading = true; this.error = ''; this.summary = null; this.project = null; this.versions = []; this.deliveries = []; this.activities = []; this.occurrences = []; this.pages = {}
      try {
        const [project, occurrences] = await Promise.all([
          api.get(`projects/${id}/`),
          api.get('occurrences/', { params: { project: id, page: query.occ_page || 1 } }),
        ])
        if (sequence !== this.sequence) return
        this.project = project.data; this.occurrences = occurrences.data.results
        this.pages.occurrences = { next: Boolean(occurrences.data.next), previous: Boolean(occurrences.data.previous) }
        if (project.data.project_type === 'recurring_occasion' && !query.occurrence) return
        const params = { project: id, ...(query.occurrence ? { occurrence: query.occurrence } : {}) }
        const [summary, versions, deliveries, activities] = await Promise.all([
          api.get(`projects/${id}/workflow/`, { params: query.occurrence ? { occurrence: query.occurrence } : {} }),
          api.get('versions/', { params: { ...params, page: query.vpage || 1 } }),
          api.get('deliveries/', { params: { ...params, page: query.dpage || 1 } }),
          api.get('workflow-activities/', { params: { ...params, page: query.apage || 1 } }),
        ])
        if (sequence !== this.sequence) return
        // In project scope, folder records belong to their own tabs and actions.
        const inScope = row => query.occurrence || row.occurrence == null
        this.summary = summary.data
        this.versions = versions.data.results.filter(inScope)
        this.deliveries = deliveries.data.results.filter(inScope)
        this.activities = activities.data.results.filter(inScope)
        for (const [name, response] of [['versions', versions], ['deliveries', deliveries], ['activities', activities]]) this.pages[name] = { next: Boolean(response.data.next), previous: Boolean(response.data.previous) }
      } catch (error) { if (sequence === this.sequence) this.error = workflowError(error) }
      finally { if (sequence === this.sequence) this.loading = false }
    },
    async act(url, data) {
      if (this.busy) return false
      this.busy = true; this.actionError = ''
      const id = this.currentId, query = { ...this.currentQuery }, sequence = this.sequence
      try {
        await api.post(url, data)
        if (sequence === this.sequence) await this.load(id, query)
        return true
      } catch (error) {
        if (sequence === this.sequence) {
          if (error.response?.status === 409) await this.load(id, query)
          this.actionError = workflowError(error)
        }
        return false
      } finally { this.busy = false }
    },
  },
})
