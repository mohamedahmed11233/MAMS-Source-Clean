<script setup>
import { onBeforeUnmount, ref, watch } from 'vue'
import { api } from '../services/api'
const props = defineProps({ kind: String, label: String, compact: Boolean, placeholder: String, modelValue: { type: [String, Number], default: '' } })
const emit = defineEmits(['update:modelValue', 'selected'])
const open = ref(false), term = ref(''), records = ref([]), next = ref(false), page = ref(1), busy = ref(false), error = ref('')
const selectedLabel = ref(''), selectedId = ref('')
watch(() => props.modelValue, value => { if (String(value) !== selectedId.value) selectedLabel.value = '' })
let sequence = 0
async function load(number = 1) {
  const current = ++sequence; busy.value = true; error.value = ''; page.value = number
  try {
    const { data } = await api.get('library/options/', { params: { kind: props.kind, q: term.value, page: number, page_size: 10 } })
    if (sequence === current) { records.value = data.results; next.value = Boolean(data.next) }
  } catch { if (sequence === current) { records.value = []; error.value = 'تعذر تحميل الخيارات.' } }
  finally { if (sequence === current) busy.value = false }
}
function select(record) { selectedLabel.value = record.name || record.username; selectedId.value = String(record.id); emit('selected', record); emit('update:modelValue', selectedId.value); open.value = false }
function leave(event) { if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) open.value = false }
onBeforeUnmount(() => sequence++)
</script>
<template>
  <div class="relative library-lookup" :class="{ 'is-compact': compact }" @keydown.esc="open = false" @focusout="leave">
    <span v-if="!compact" class="mb-1 block text-sm">{{ label }}</span>
    <div class="flex gap-2"><button type="button" class="secondary flex-1 text-start" :class="{ 'has-value': modelValue }" :aria-label="`${label}: ${modelValue ? selectedLabel || 'مرشح محدد' : 'الكل'}`" :aria-expanded="open" @click="open = !open; open && load()">{{ modelValue ? selectedLabel || 'مرشح محدد — تغيير' : compact ? placeholder || label : 'الكل — اختر من القائمة' }}<span v-if="compact" class="library-chevron" /></button><button v-if="modelValue" type="button" class="secondary" :aria-label="`مسح ${label}`" @click="emit('update:modelValue', '')">×</button></div>
    <div v-if="open" class="absolute inset-x-0 top-full z-20 mt-1 rounded-lg border border-slate-600 bg-slate-900 p-3 shadow-xl">
      <div class="flex gap-2"><input v-model="term" class="field min-w-0" :aria-label="`بحث ${label}`" maxlength="200" @keydown.enter.prevent="load()" /><button type="button" class="secondary" @click="load()">بحث</button></div>
      <p v-if="busy" role="status">جارٍ التحميل…</p><p v-else-if="error" role="alert">{{ error }} <button type="button" class="underline" @click="load(page)">إعادة المحاولة</button></p>
      <template v-else><p v-if="!records.length" class="py-3 text-slate-400">لا توجد خيارات.</p><button v-for="record in records" :key="record.id" type="button" class="block w-full rounded p-2 text-start hover:bg-slate-800" @click="select(record)">{{ record.name || record.username }}</button>
        <div class="mt-2 flex justify-between"><button type="button" class="secondary" :disabled="page <= 1" @click="load(page - 1)">السابق</button><button type="button" class="secondary" :disabled="!next" @click="load(page + 1)">التالي</button></div>
      </template>
    </div>
  </div>
</template>
