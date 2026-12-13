<script setup>
import { onMounted, reactive, ref } from 'vue'
import { api, formError, roleLabels } from '../services/api'
import { useAuthStore } from '../stores/auth'
import PasswordFields from '../components/PasswordFields.vue'
const auth = useAuthStore()
const users = ref([]), count = ref(0), page = ref(1), loading = ref(false), busy = ref(false)
const error = ref(''), notice = ref(''), mode = ref(''), selected = ref(null)
const password = ref(''), confirmation = ref('')
const blank = () => ({ username: '', first_name: '', last_name: '', email: '', role: 'viewer', is_active: true })
const form = reactive(blank())
async function load() {
  loading.value = true; error.value = ''
  try { const { data } = await api.get('users/', { params: { page: page.value } }); users.value = data.results; count.value = data.count }
  catch (e) { users.value = []; count.value = 0; error.value = formError(e) }
  finally { loading.value = false }
}
function openEditor(user = null, action = 'edit') {
  selected.value = user; mode.value = user ? action : 'create'; error.value = ''; notice.value = ''
  Object.assign(form, user ? Object.fromEntries(Object.keys(blank()).map(key => [key, user[key]])) : blank())
  password.value = ''; confirmation.value = ''
}
function close() { mode.value = ''; password.value = ''; confirmation.value = '' }
async function save() {
  if (busy.value) return
  error.value = ''; notice.value = ''
  const displayName = mode.value === 'create' ? form.first_name.trim() : ''
  if (mode.value === 'create' && !displayName) { error.value = 'أدخل الاسم المعروض.'; return }
  if (mode.value === 'password' && password.value !== confirmation.value) { error.value = 'كلمتا المرور غير متطابقتين.'; return }
  busy.value = true
  try {
    if (mode.value === 'password') await api.post(`users/${selected.value.id}/password/`, { new_password: password.value, new_password_confirm: confirmation.value })
    else if (mode.value === 'create') {
      await api.post('users/', {
        username: form.username, password: password.value, role: form.role, first_name: displayName,
      })
    }
    else await api.patch(`users/${selected.value.id}/`, { ...form })
    close(); notice.value = 'تم حفظ التغييرات.'; await load()
  } catch (e) { error.value = formError(e) }
  finally { busy.value = false; password.value = ''; confirmation.value = '' }
}
async function go(delta) { page.value += delta; await load() }
onMounted(load)
</script>

<template>
  <div class="mb-8 flex flex-wrap items-center justify-between gap-4">
    <div><h1 class="text-3xl font-semibold">المستخدمون</h1><p class="mt-3 text-slate-400">إدارة الحسابات والأدوار وإتاحة الوصول.</p></div>
    <button class="primary" :disabled="busy" @click="openEditor()">إضافة مستخدم</button>
  </div>
  <p v-if="error" role="alert" class="notice">{{ error }}</p>
  <p v-if="notice" role="status" class="success">{{ notice }}</p>
  <section v-if="mode" class="panel mb-8" aria-labelledby="edit-title">
    <h2 id="edit-title" class="mb-6 text-xl font-semibold">{{ mode === 'create' ? 'إضافة مستخدم' : mode === 'password' ? 'إعادة تعيين كلمة المرور' : 'تعديل الحساب' }}</h2>
    <form class="grid gap-5 sm:grid-cols-2" @submit.prevent="save">
      <template v-if="mode !== 'password'">
        <label class="field">اسم المستخدم<input v-model="form.username" maxlength="150" dir="auto" autocomplete="off" required :disabled="busy" /></label>
        <label v-if="mode === 'create'" class="field">كلمة المرور<input v-model="password" type="password" autocomplete="new-password" minlength="8" maxlength="4096" required :disabled="busy" /></label>
        <label v-if="mode === 'edit'" class="field">البريد الإلكتروني<input v-model="form.email" type="email" maxlength="254" dir="ltr" :disabled="busy" /></label>
        <label class="field">{{ mode === 'create' ? 'الاسم المعروض' : 'الاسم الأول أو الاسم المعروض' }}<input v-model="form.first_name" maxlength="150" dir="auto" :required="mode === 'create'" :disabled="busy" /></label>
        <label v-if="mode === 'edit'" class="field">اسم العائلة<input v-model="form.last_name" maxlength="150" :disabled="busy" /></label>
        <label class="field">الدور<select v-model="form.role" :disabled="busy || selected?.id === auth.user?.id"><option v-for="(label, role) in roleLabels" :key="role" :value="role">{{ label }}</option></select></label>
        <label v-if="mode === 'edit'" class="flex items-center gap-3"><input v-model="form.is_active" type="checkbox" :disabled="busy || selected?.id === auth.user?.id" />الحساب نشط</label>
      </template>
      <PasswordFields v-if="mode === 'password'" v-model:password="password" v-model:confirmation="confirmation" :disabled="busy" />
      <div class="flex gap-4 sm:col-span-2"><button class="primary" :disabled="busy">{{ busy ? 'جارٍ الحفظ…' : 'حفظ' }}</button><button type="button" class="secondary" :disabled="busy" @click="close">إلغاء</button></div>
    </form>
  </section>
  <p v-if="loading" role="status">جارٍ تحميل المستخدمين…</p>
  <div v-else-if="!error && users.length" class="overflow-x-auto rounded-xl border border-slate-700">
    <table class="w-full text-start"><caption class="sr-only">قائمة حسابات المستخدمين</caption><thead class="bg-slate-900"><tr><th>اسم المستخدم</th><th>الاسم</th><th>الدور</th><th>الحالة</th><th>الإجراءات</th></tr></thead>
      <tbody><tr v-for="user in users" :key="user.id" class="border-t border-slate-800"><td dir="auto">{{ user.username }}</td><td>{{ user.first_name }} {{ user.last_name }}</td><td>{{ roleLabels[user.role] }}</td><td>{{ user.is_active ? 'نشط' : 'معطل' }}</td><td><div class="flex flex-wrap gap-3"><button class="text-cyan-300 underline" :disabled="busy" @click="openEditor(user)">تعديل <span class="sr-only">{{ user.username }}</span></button><button v-if="user.id !== auth.user?.id" class="text-slate-300 underline" :disabled="busy" @click="openEditor(user, 'password')">إعادة تعيين كلمة المرور <span class="sr-only">{{ user.username }}</span></button></div></td></tr></tbody>
    </table>
  </div>
  <p v-else-if="!error" class="panel">لا توجد حسابات لعرضها.</p>
  <button v-if="error && !mode" class="secondary" @click="load">إعادة المحاولة</button>
  <nav class="mt-6 flex flex-wrap items-center gap-4" aria-label="صفحات المستخدمين"><button class="secondary" :disabled="page <= 1 || loading" @click="go(-1)">السابق</button><span>الصفحة {{ page }} · {{ count }} حساب</span><button class="secondary" :disabled="page * 50 >= count || loading" @click="go(1)">التالي</button></nav>
</template>
