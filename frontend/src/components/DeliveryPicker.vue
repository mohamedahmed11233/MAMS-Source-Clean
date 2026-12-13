<script setup>
import { nextTick, ref, watch } from 'vue'
import { api } from '../services/api'

const props = defineProps({
  label: String,
  resource: String,
  placeholder: String,
  value: String,
  params: { type: Object, default: () => ({}) },
})
const emit = defineEmits(['select'])
const open = ref(false), toggle = ref(null), options = ref([])
const loading = ref(false), error = ref(false), page = ref(1), next = ref(false), previous = ref(false)

watch([open, () => props.resource, () => props.params], ([shown], _, onCleanup) => {
  page.value = 1
  if (!shown) return
  load(1)
  onCleanup(() => request++)
})

let request = 0
async function load(number) {
  const current = ++request
  loading.value = true
  error.value = false
  try {
    const { data } = await api.get(props.resource, { params: { ...props.params, page: number } })
    if (current !== request) return
    options.value = data.results
    page.value = number
    next.value = Boolean(data.next)
    previous.value = Boolean(data.previous)
  } catch {
    if (current === request) { error.value = true; page.value = number }
  } finally {
    if (current === request) loading.value = false
  }
}

async function choose(record) {
  open.value = false
  emit('select', record)
  await nextTick()
  toggle.value?.focus()
}

function leave(event) {
  if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) open.value = false
}

function caption(record) {
  if (props.resource !== 'versions/') return record.name || record.title
  return `النسخة ${record.number} · رقم السجل ${record.id}`
}
</script>

<template>
  <div class="deliveries-picker" @focusout="leave" @keydown.esc.stop="open = false; toggle?.focus()">
    <span v-if="label" class="deliveries-filter-label">{{ label }}</span>
    <div class="deliveries-picker-control">
      <button ref="toggle" class="deliveries-select" type="button" :aria-label="label || placeholder" :aria-expanded="open" @click="open = !open">
        <span dir="auto">{{ value || placeholder }}</span><span class="deliveries-chevron" aria-hidden="true" />
      </button>
      <div v-if="open" class="deliveries-options">
        <button type="button" class="deliveries-option" @click="choose(null)">{{ placeholder }}</button>
        <p v-if="loading" role="status">جارٍ تحميل الخيارات…</p>
        <template v-else-if="error">
          <p role="alert">تعذر تحميل الخيارات</p>
          <button type="button" class="deliveries-option" @click="load(page)">إعادة المحاولة</button>
        </template>
        <template v-else>
          <p v-if="!options.length">لا توجد خيارات متاحة</p>
          <div v-else class="deliveries-options-list">
            <button v-for="record in options" :key="record.id" type="button" class="deliveries-option" dir="auto" @click="choose(record)">{{ caption(record) }}</button>
          </div>
          <div v-if="previous || next" class="deliveries-options-pages">
            <button type="button" :disabled="!previous" @click="load(page - 1)">السابق</button>
            <button type="button" :disabled="!next" @click="load(page + 1)">التالي</button>
          </div>
        </template>
      </div>
    </div>
  </div>
</template>
