<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../services/api'
import { useAuthStore } from '../stores/auth'
import DeliveryPicker from '../components/DeliveryPicker.vue'
import '../deliveries.css'

const route = useRoute(), router = useRouter(), auth = useAuthStore()
const canCreate = computed(() => ['administrator', 'editor'].includes(auth.user?.role))
const createOpen = ref(false)
const items = ref([]), count = ref(null), next = ref(false), previous = ref(false)
const loading = ref(false), error = ref(false), retry = ref(0)
const context = reactive({ projects: {}, occurrences: {}, versions: {}, assets: {} })
const failedImages = ref({})
const chosen = reactive({})
const pageSize = 50
const queryId = key => typeof route.query[key] === 'string' ? route.query[key] : ''
const filters = computed(() => Object.fromEntries(
  ['project', 'occurrence', 'version'].map(key => [key, queryId(key)]).filter(([, value]) => value),
))
const occurrenceParams = computed(() => filters.value.project ? { project: filters.value.project } : {})
const versionParams = computed(() => {
  const { project, occurrence } = filters.value
  return { ...(project && { project }), ...(occurrence && { occurrence }) }
})
const page = computed(() => queryId('page') === 'last'
  ? Math.max(1, Math.ceil(count.value / pageSize))
  : Number(queryId('page') || 1))
const formatNumber = new Intl.NumberFormat('ar-EG')
const number = value => formatNumber.format(value)
const date = new Intl.DateTimeFormat('ar-EG', { dateStyle: 'medium', timeZone: 'Africa/Cairo' })
const time = new Intl.DateTimeFormat('ar-EG', { timeStyle: 'short', timeZone: 'Africa/Cairo' })
const statusLabels = { pending: 'قيد الانتظار', delivered: 'تم التسليم', cancelled: 'ملغى' }
const kindLabels = { internal_delivery: 'تسليم داخلي', internal_presentation: 'عرض داخلي للقيادة' }
const range = computed(() => {
  if (!items.value.length) return 'عرض ٠'
  const first = (page.value - 1) * pageSize + 1
  return `عرض ${number(first)}–${number(first + items.value.length - 1)} من ${number(count.value)}`
})

watch(() => auth.user?.id, () => {
  for (const key of Object.keys(chosen)) delete chosen[key]
  createOpen.value = false
})

watch([() => route.query, retry, () => auth.user], async (_, __, onCleanup) => {
  let current = true
  onCleanup(() => { current = false })
  loading.value = true
  error.value = false
  items.value = []
  count.value = null
  next.value = false
  previous.value = false
  failedImages.value = {}
  for (const resource of Object.keys(context)) context[resource] = {}

  try {
    const { data } = await api.get('deliveries/', { params: { ...filters.value, page: queryId('page') || 1 } })
    if (!current) return
    items.value = data.results
    count.value = data.count
    next.value = Boolean(data.next)
    previous.value = Boolean(data.previous)
  } catch {
    if (current) error.value = true
  } finally {
    if (current) loading.value = false
  }
  if (!current || error.value) return

  // Load each visible relation once per page. Related records can be unavailable independently.
  const ids = (key) => [...new Set(items.value.map(item => item[key]).filter(Boolean))]
  const resources = { projects: ids('project'), occurrences: ids('occurrence'), versions: ids('version') }
  const lookups = Object.entries(resources).flatMap(([resource, values]) => values.map(id => [resource, id]))
  await hydrate(lookups, () => current)
  if (!current) return
  const outputs = [...new Set(Object.values(context.versions).map(version => version.output_asset).filter(Boolean))]
  await hydrate(outputs.map(id => ['assets', id]), () => current)
}, { immediate: true })

async function hydrate(lookups, isCurrent) {
  for (let index = 0; index < lookups.length && isCurrent(); index += 6) {
    await Promise.allSettled(lookups.slice(index, index + 6).map(async ([resource, id]) => {
      const { data } = await api.get(`${resource}/${id}/`)
      if (isCurrent()) context[resource][id] = data
    }))
  }
}

function chosenLabel(key, resource) {
  const id = filters.value[key]
  if (!id) return ''
  const record = chosen[key]?.id === id ? chosen[key].record : context[resource][id]
  if (key === 'version' && record) return `النسخة ${record.number}`
  return record?.name || record?.title || `رقم ${number(id)}`
}

function selectFilter(key, record) {
  const query = { ...filters.value }
  if (record) {
    query[key] = String(record.id)
    chosen[key] = { id: query[key], record }
  } else {
    delete query[key]
    delete chosen[key]
  }
  if (key === 'project') delete query.occurrence
  if (key !== 'version') delete query.version
  router.push({ name: 'deliveries', query })
}

function turn(offset) {
  router.push({ name: 'deliveries', query: { ...filters.value, page: String(page.value + offset) } })
}

function workflowLink(project, occurrence) {
  return { name: 'project-workflow', params: { id: project }, query: { tab: 'delivery', ...(occurrence && { occurrence }) } }
}

function beginDelivery(project) {
  if (project && canCreate.value) router.push(workflowLink(project.id))
}

function output(item) {
  return context.assets[context.versions[item.version]?.output_asset]
}
</script>

<template>
  <section class="deliveries-view" aria-labelledby="deliveries-title">
    <header class="deliveries-heading">
      <div><h1 id="deliveries-title">التسليمات</h1><span v-if="count !== null" class="deliveries-count" aria-live="polite">{{ number(count) }} تسليم</span></div>
      <button v-if="canCreate" type="button" class="mams-button mams-button-primary" :aria-expanded="createOpen" aria-controls="deliveries-create" @click="createOpen = !createOpen"><span aria-hidden="true">+</span> تسليم جديد</button>
    </header>

    <div v-if="canCreate && createOpen" id="deliveries-create" class="deliveries-create">
      <DeliveryPicker resource="projects/" label="مشروع التسليم" placeholder="اختر المشروع" @select="beginDelivery" />
      <p>اختر مشروعًا للانتقال إلى تسجيل طلب التسليم لنسخة معتمدة.</p>
    </div>

    <div class="deliveries-filters" role="group" aria-label="فلاتر التسليمات">
      <DeliveryPicker resource="projects/" label="المشروع" placeholder="جميع المشاريع" :value="chosenLabel('project', 'projects')" @select="selectFilter('project', $event)" />
      <DeliveryPicker resource="occurrences/" label="المجلد" placeholder="جميع المجلدات" :value="chosenLabel('occurrence', 'occurrences')" :params="occurrenceParams" @select="selectFilter('occurrence', $event)" />
      <DeliveryPicker resource="versions/" label="النسخة" placeholder="جميع النسخ" :value="chosenLabel('version', 'versions')" :params="versionParams" @select="selectFilter('version', $event)" />
      <button type="button" class="deliveries-reset" :disabled="!Object.keys(filters).length" @click="router.push({ name: 'deliveries' })">مسح الفلاتر</button>
    </div>

    <div class="deliveries-table-wrap" :aria-busy="loading">
      <table class="deliveries-table" aria-label="سجل التسليمات">
        <thead>
          <tr>
            <th scope="col">معاينة / الأصل</th><th scope="col">الحالة</th><th scope="col">المستلم</th><th scope="col">النوع</th>
            <th scope="col">المشروع والمجلد</th><th scope="col">النسخة</th><th scope="col">تاريخ الإنشاء</th><th scope="col">تاريخ التسليم</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="loading"><td colspan="8" class="deliveries-state" role="status">جارٍ تحميل التسليمات…</td></tr>
          <tr v-else-if="error"><td colspan="8" class="deliveries-state"><p role="alert">تعذر تحميل التسليمات.</p><button class="mams-button" type="button" @click="retry++">إعادة المحاولة</button></td></tr>
          <tr v-else-if="!items.length"><td colspan="8" class="deliveries-state"><strong>{{ Object.keys(filters).length ? 'لا توجد تسليمات تطابق الفلاتر' : 'لا توجد تسليمات مسجلة' }}</strong></td></tr>
          <tr v-for="item in items" v-else :key="item.id">
            <td>
              <RouterLink v-if="output(item)" class="deliveries-preview" :to="`/assets/${output(item).id}`" :aria-label="`فتح الأصل: ${output(item).original_filename}`">
                <img v-if="output(item).thumbnail_url && !failedImages[output(item).id]" :src="output(item).thumbnail_url" alt="" loading="lazy" @error="failedImages[output(item).id] = true" />
                <span v-else aria-hidden="true">↗</span>
              </RouterLink>
              <span v-else class="deliveries-preview" aria-label="الأصل غير متاح">—</span>
            </td>
            <td><span class="deliveries-status" :class="`is-${item.status}`">{{ statusLabels[item.status] }}</span></td>
            <td><RouterLink class="deliveries-recipient" :to="{ name: 'delivery-detail', params: { id: item.id }, query: route.query }" dir="auto">{{ item.recipient }}</RouterLink></td>
            <td><span class="deliveries-kind">{{ kindLabels[item.kind] }}</span></td>
            <td>
              <RouterLink class="deliveries-project" :to="workflowLink(item.project, item.occurrence)" dir="auto">{{ context.projects[item.project]?.name || `المشروع ${number(item.project)}` }}</RouterLink>
              <small v-if="item.occurrence" dir="auto">{{ context.occurrences[item.occurrence]?.title || `المجلد ${number(item.occurrence)}` }}</small>
            </td>
            <td><span class="deliveries-version">النسخة {{ number(item.version_number) }}</span></td>
            <td><time :datetime="item.created_at">{{ date.format(new Date(item.created_at)) }}<small>{{ time.format(new Date(item.created_at)) }}</small></time></td>
            <td><time v-if="item.delivered_at" :datetime="item.delivered_at">{{ date.format(new Date(item.delivered_at)) }}<small>{{ time.format(new Date(item.delivered_at)) }}</small></time><span v-else>—</span></td>
          </tr>
        </tbody>
      </table>
    </div>

    <footer v-if="count !== null" class="deliveries-pagination">
      <nav aria-label="صفحات التسليمات"><button class="mams-button" type="button" :disabled="!previous" @click="turn(-1)">السابق</button><button class="mams-button" type="button" :disabled="!next" @click="turn(1)">التالي</button></nav>
      <span>{{ range }}</span>
    </footer>
  </section>
</template>
