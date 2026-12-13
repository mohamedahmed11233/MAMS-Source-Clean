<script setup>
import { onBeforeUnmount, ref } from 'vue'
import { api } from '../services/api'
const props = defineProps({ kind: { type: String, required: true }, label: { type: String, required: true }, modelValue: { type: Array, default: () => [] }, disabled: Boolean })
const emit = defineEmits(['update:modelValue'])
const open = ref(false), records = ref([]), page = ref(1), previous = ref(false), next = ref(false), loading = ref(false), error = ref('')
let sequence = 0
async function load(number = 1) {
  const current = ++sequence; loading.value = true; error.value = ''; page.value = number
  try {
    const { data } = await api.get(`${props.kind}/`, { params: { page: number } })
    if (current !== sequence) return
    records.value = data.results; previous.value = Boolean(data.previous); next.value = Boolean(data.next)
  } catch { if (current === sequence) { records.value = []; error.value = 'تعذر تحميل الخيارات. أعد المحاولة.' } }
  finally { if (current === sequence) loading.value = false }
}
function toggle(record) {
  if (props.disabled) return
  emit('update:modelValue', props.modelValue.some(item => item.id === record.id) ? props.modelValue.filter(item => item.id !== record.id) : [...props.modelValue, record])
}
function expand() { open.value = !open.value; if (open.value) load() }
onBeforeUnmount(() => sequence++)
</script>
<template>
  <div class="upload-taxonomy">
    <span class="upload-label">{{ label }}</span>
    <div class="upload-selected-labels"><span v-for="record in modelValue" :key="record.id" class="upload-label-chip"><span dir="auto">{{ record.name }}</span><button type="button" :disabled="disabled" :aria-label="`إزالة ${record.name}`" @click="toggle(record)">×</button></span><button type="button" class="upload-picker-trigger" :disabled="disabled" :aria-expanded="open" @click="expand">اختيار {{ label }} <span aria-hidden="true">+</span></button></div>
    <div v-if="open" class="upload-options-list">
      <p v-if="loading" role="status">جارٍ تحميل الخيارات…</p>
      <p v-else-if="error" role="alert">{{ error }} <button class="upload-text-button" type="button" :disabled="disabled" @click="load(page)">إعادة المحاولة</button></p>
      <template v-else><p v-if="!records.length">لا توجد خيارات متاحة.</p><label v-for="record in records" :key="record.id"><input type="checkbox" :disabled="disabled" :checked="modelValue.some(item => item.id === record.id)" @change="toggle(record)" /><span dir="auto">{{ record.name }}</span></label><nav v-if="next || previous" aria-label="صفحات خيارات الرفع"><button type="button" :disabled="disabled || !previous" @click="load(page - 1)">السابق</button><span>{{ page }}</span><button type="button" :disabled="disabled || !next" @click="load(page + 1)">التالي</button></nav></template>
    </div>
  </div>
</template>
