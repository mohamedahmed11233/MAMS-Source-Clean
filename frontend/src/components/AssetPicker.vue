<script setup>
import { onBeforeUnmount, ref } from 'vue'
import { api } from '../services/api'
const props = defineProps({ modelValue: { type: Array, default: () => [] }, multiple: Boolean, label: { type: String, default: 'اختيار أصل' } })
const emit = defineEmits(['update:modelValue'])
const open = ref(false), term = ref(''), assets = ref([]), page = ref(1), next = ref(false), loading = ref(false), error = ref('')
let sequence = 0
async function load(number = 1) {
  const current = ++sequence; loading.value = true; error.value = ''; page.value = number
  try {
    const { data } = await api.get('assets/', { params: { q: term.value, page: number, page_size: 10 } })
    if (current === sequence) { assets.value = data.results; next.value = Boolean(data.next) }
  } catch { if (current === sequence) { assets.value = []; error.value = 'تعذر تحميل الأصول.' } }
  finally { if (current === sequence) loading.value = false }
}
function select(asset) {
  if (props.modelValue.some(item => item.id === asset.id)) emit('update:modelValue', props.modelValue.filter(item => item.id !== asset.id))
  else emit('update:modelValue', props.multiple ? [...props.modelValue, asset] : [asset])
}
onBeforeUnmount(() => sequence++)
</script>
<template>
  <div class="space-y-2"><p class="text-sm">{{ label }}</p><p v-for="asset in modelValue" :key="asset.id" class="break-words text-sm text-cyan-300" dir="auto">{{ asset.original_filename }}</p>
    <button class="secondary" type="button" :aria-expanded="open" @click="open = !open; open && load()">{{ label }}</button>
    <div v-if="open" class="rounded-lg border border-slate-700 p-3">
      <div class="flex gap-2"><input v-model="term" class="field" :aria-label="`بحث ${label}`" maxlength="200" @keydown.enter.prevent="load()" /><button type="button" class="secondary" @click="load()">بحث</button></div>
      <p v-if="loading" role="status">جارٍ التحميل…</p><p v-else-if="error" role="alert">{{ error }}</p>
      <template v-else><p v-if="!assets.length" class="py-3 text-slate-400">لا توجد أصول متاحة.</p><button v-for="asset in assets" :key="asset.id" type="button" :aria-pressed="modelValue.some(item => item.id === asset.id)" class="block w-full break-words rounded p-2 text-start hover:bg-slate-800" @click="select(asset)">{{ modelValue.some(item => item.id === asset.id) ? '✓ ' : '' }}{{ asset.original_filename }}</button><div class="mt-2 flex gap-2"><button class="secondary" type="button" :disabled="page <= 1" @click="load(page - 1)">السابق</button><button class="secondary" type="button" :disabled="!next" @click="load(page + 1)">التالي</button></div></template>
    </div>
  </div>
</template>
