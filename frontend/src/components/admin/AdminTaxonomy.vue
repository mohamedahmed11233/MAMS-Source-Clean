<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { api } from '../../services/api'
import { adminError, adminSections } from '../../services/admin'
import AdminPager from './AdminPager.vue'

const props = defineProps({ kind: { type: String, required: true } })
const title = computed(() => adminSections[props.kind].label)
const noun = computed(() => props.kind === 'tags' ? 'وسم' : 'تصنيف')
const form = reactive({ name: '', description: '', is_sensitive: false })
const page = ref(1), count = ref(0), items = ref([]), next = ref(false)
const mode = ref(''), target = ref(null), loading = ref(true), busy = ref(false)
const loadError = ref(''), error = ref(''), notice = ref('')
async function load(number = 1) {
  if (!Number.isInteger(number) || number < 1) return
  loading.value = true
  loadError.value = ''
  try {
    const { data } = await api.get(`${props.kind}/`, { params: { page: number } })
    page.value = number
    count.value = data.count
    items.value = data.results
    next.value = Boolean(data.next)
  } catch (failure) { loadError.value = adminError(failure) }
  finally { loading.value = false }
}
function begin(action, item = null) {
  mode.value = action
  target.value = item
  error.value = notice.value = ''
  Object.assign(form, { name: item?.name || '', description: item?.description || '', is_sensitive: item?.is_sensitive || false })
}
async function save() {
  if (busy.value || !mode.value) return
  const action = mode.value
  const path = `${props.kind}/`
  const payload = { ...form, name: form.name.trim() }
  if (action !== 'delete' && !payload.name) { error.value = 'أدخل اسمًا.'; return }
  busy.value = true
  error.value = ''
  try {
    if (action === 'delete') await api.delete(`${path}${target.value.id}/`)
    else if (action === 'edit') await api.patch(`${path}${target.value.id}/`, payload)
    else await api.post(path, payload)
    mode.value = ''
    notice.value = action === 'delete' ? 'تم نقل العنصر إلى سلة المحذوفات.' : 'تم حفظ العنصر.'
    const previous = action === 'delete' && items.value.length === 1 && page.value > 1
    await load(action === 'create' ? 1 : page.value - Number(previous))
  } catch (failure) {
    error.value = failure.response?.data?.name ? 'تحقق من الاسم؛ قد يكون مستخدمًا بالفعل.' : adminError(failure)
  } finally { busy.value = false }
}
onMounted(() => load())
</script>
<template>
  <header class="admin-heading"><h1>{{ title }} <span v-if="!loading && !loadError" class="admin-badge">{{ count }} {{ noun }}</span></h1><button class="mams-button mams-button-primary" :disabled="busy" @click="begin('create')">+ {{ noun }} جديد</button></header>
  <p v-if="error || loadError" role="alert" class="admin-message admin-error">{{ error || loadError }} <button v-if="loadError" class="mams-button" @click="load(page)">إعادة المحاولة</button></p>
  <p v-if="notice" role="status" class="admin-message">{{ notice }}</p>
  <form v-if="mode && mode !== 'delete'" class="admin-card admin-form" @submit.prevent="save">
    <h2>{{ mode === 'create' ? `إضافة ${noun}` : `تعديل ${noun}` }}</h2>
    <label>الاسم<input v-model="form.name" maxlength="100" required :disabled="busy" /></label>
    <label>الوصف (اختياري)<textarea v-model="form.description" rows="2" :disabled="busy" /></label>
    <label class="admin-check"><input v-model="form.is_sensitive" type="checkbox" :disabled="busy" /> حساس</label>
    <div class="admin-actions"><button class="mams-button mams-button-primary" :disabled="busy">حفظ</button><button type="button" class="mams-button" :disabled="busy" @click="begin('')">إلغاء</button></div>
  </form>
  <div v-else-if="mode === 'delete'" class="admin-card admin-form" role="group" aria-label="تأكيد النقل للسلة">
    <p>نقل «<bdi>{{ target.name }}</bdi>» إلى سلة المحذوفات؟</p>
    <div class="admin-actions"><button class="mams-button admin-danger" :disabled="busy" @click="save">تأكيد النقل للسلة</button><button class="mams-button" :disabled="busy" @click="begin('')">إلغاء</button></div>
  </div>
  <section class="admin-card admin-table-wrap" :aria-busy="loading">
    <table class="admin-table"><thead><tr><th scope="col">اسم {{ noun }}</th><th scope="col">الوصف</th><th scope="col">الحساسية</th><th scope="col">الإجراءات</th></tr></thead>
      <tbody><tr v-if="loading || loadError || !items.length"><td colspan="4" class="admin-empty">{{ loading ? 'جارٍ التحميل…' : loadError ? 'تعذر تحميل القائمة.' : 'لا توجد عناصر.' }}</td></tr>
        <tr v-for="item in !loading && !loadError ? items : []" :key="item.id"><td><strong dir="auto">{{ item.name }}</strong></td><td dir="auto">{{ item.description || '—' }}</td><td><span class="admin-badge" :class="{ 'is-danger': item.is_sensitive }">{{ item.is_sensitive ? 'حساس' : 'عادي' }}</span></td><td><div class="admin-actions"><button class="mams-button" :disabled="busy" @click="begin('edit', item)">تعديل</button><button class="mams-button" :disabled="busy" @click="begin('delete', item)">نقل إلى السلة</button></div></td></tr>
      </tbody>
    </table>
    <AdminPager v-if="!loadError" :page="page" :count="count" :length="items.length" :next="next" :busy="loading || busy" @page="load" />
  </section>
</template>
