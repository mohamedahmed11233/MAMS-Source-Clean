<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { api, roleLabels } from '../../services/api'
import { adminError, resourceLabels } from '../../services/admin'
import AssetPicker from '../AssetPicker.vue'
import LibraryLookup from '../LibraryLookup.vue'

const types = { 'assets.asset': '', 'projects.project': 'project', 'assets.category': 'category', 'assets.tag': 'tag' }
const capabilities = { can_view: 'عرض', can_preview: 'معاينة', can_download: 'تنزيل', can_edit: 'تعديل' }
const resource = ref('assets.asset'), assets = ref([]), selected = ref('')
const users = ref([]), directory = ref({}), userPage = ref(1), usersNext = ref(false), userLoading = ref(false)
const grants = ref([]), restricted = ref(false), selectedUser = ref('')
const loaded = ref(false), loading = ref(false), busy = ref(false)
const error = ref(''), userError = ref(''), notice = ref('')
const objectId = computed(() => resource.value === 'assets.asset' ? assets.value[0]?.id : Number(selected.value) || null)
const availableUsers = computed(() => users.value.filter(user => user.is_active !== false && !grants.value.some(grant => grant.user === user.id)))
let sequence = 0
watch(resource, () => { assets.value = []; selected.value = '' })
watch([resource, objectId], () => {
  sequence++
  loaded.value = loading.value = false
  restricted.value = false
  grants.value = []
  error.value = notice.value = ''
}, { flush: 'sync' })
onBeforeUnmount(() => { sequence++ })

async function loadUsers(page = 1) {
  userLoading.value = true
  userError.value = ''
  selectedUser.value = ''
  try {
    const { data } = await api.get('users/', { params: { page } })
    users.value = data.results
    for (const user of users.value) directory.value[user.id] = user
    userPage.value = page
    usersNext.value = Boolean(data.next)
  } catch (failure) { userError.value = adminError(failure) }
  finally { userLoading.value = false }
}
async function loadPolicy() {
  if (!objectId.value || busy.value) return
  const current = ++sequence
  loaded.value = false
  loading.value = true
  error.value = notice.value = ''
  try {
    const { data } = await api.get('security/permissions/', { params: { resource: resource.value, object_id: objectId.value } })
    if (current !== sequence) return
    restricted.value = data.restricted
    grants.value = data.grants
    loaded.value = true
  } catch (failure) { if (current === sequence) error.value = adminError(failure) }
  finally { if (current === sequence) loading.value = false }
}
function addUser() {
  const user = availableUsers.value.find(user => user.id === Number(selectedUser.value))
  if (!loaded.value || busy.value || !user) return
  grants.value.push({ user: user.id, can_view: true, can_edit: false, can_download: false, can_preview: false })
  selectedUser.value = ''
}
function setGrant(row, key, checked) {
  row[key] = checked
  if (key === 'can_view' && !checked) for (const permission of ['can_edit', 'can_preview', 'can_download']) row[permission] = false
}
async function save() {
  if (!loaded.value || !objectId.value || busy.value) return
  const current = sequence
  busy.value = true
  error.value = notice.value = ''
  try {
    await api.post('security/permissions/', { resource: resource.value, object_id: objectId.value, restricted: restricted.value, grants: grants.value })
    if (current === sequence) notice.value = 'تم حفظ الصلاحيات.'
  } catch (failure) { if (current === sequence) error.value = adminError(failure) }
  finally { busy.value = false }
}
onMounted(() => loadUsers())
</script>
<template>
  <header class="admin-heading"><h1>صلاحيات العناصر</h1><span class="admin-badge">مدير النظام يحتفظ بالوصول</span></header>
  <div class="admin-card admin-permission-select">
    <label>نوع العنصر<select v-model="resource" :disabled="busy"><option v-for="(_, type) in types" :key="type" :value="type">{{ resourceLabels[type] }}</option></select></label>
    <div><AssetPicker v-if="resource === 'assets.asset'" v-model="assets" label="اختيار الأصل" /><LibraryLookup v-else :key="resource" v-model="selected" :kind="types[resource]" label="تحديد العنصر" /></div>
    <button class="mams-button" :disabled="!objectId || loading || busy" @click="loadPolicy">تحميل الصلاحيات الحالية</button>
  </div>
  <p class="admin-message">المعاينة والتنزيل والتعديل تتطلب صلاحية العرض. يبقى المشاهد للقراءة فقط. الحفظ يستبدل منح العنصر الحالية.</p>
  <p v-if="error" role="alert" class="admin-message admin-error">{{ error }}</p>
  <p v-if="notice" role="status" class="admin-message">{{ notice }}</p>
  <p v-if="loading" role="status" class="admin-muted">جارٍ تحميل الصلاحيات…</p>
  <section v-else-if="loaded" class="admin-card admin-table-wrap" aria-label="مصفوفة صلاحيات المستخدمين">
    <header class="admin-panel-heading"><h2>مصفوفة صلاحيات المستخدمين <span class="admin-badge">{{ grants.length }} مستخدم</span></h2><label class="admin-check"><input v-model="restricted" type="checkbox" :disabled="busy" /> تقييد الوصول</label></header>
    <table class="admin-table"><thead><tr><th scope="col">المستخدم</th><th scope="col">الدور الأساسي</th><th v-for="label in capabilities" :key="label" scope="col">{{ label }}</th><th scope="col">الإجراء</th></tr></thead>
      <tbody><tr v-if="!grants.length"><td colspan="7" class="admin-empty">لا توجد منح مخصصة لهذا العنصر.</td></tr>
        <tr v-for="row in grants" :key="row.user"><td><strong dir="auto">{{ directory[row.user]?.username || `مستخدم #${row.user}` }}</strong><small v-if="directory[row.user]?.email" dir="ltr">{{ directory[row.user].email }}</small></td><td>{{ roleLabels[directory[row.user]?.role] || '—' }}</td>
          <td v-for="(label, key) in capabilities" :key="key"><input class="admin-switch" type="checkbox" role="switch" :checked="row[key]" :disabled="busy || (key !== 'can_view' && !row.can_view)" :aria-label="`${label}: ${directory[row.user]?.username || row.user}`" @change="setGrant(row, key, $event.target.checked)" /></td>
          <td><button class="mams-button" :disabled="busy" @click="grants = grants.filter(grant => grant.user !== row.user)">إزالة المنح</button></td></tr>
      </tbody>
    </table>
    <div class="admin-panel-heading admin-actions">
      <select v-model="selectedUser" aria-label="المستخدم" :disabled="busy || userLoading"><option value="">اختر مستخدمًا</option><option v-for="user in availableUsers" :key="user.id" :value="user.id">{{ user.username }}</option></select>
      <button class="mams-button" :disabled="!selectedUser || busy" @click="addUser">إضافة مستخدم</button>
      <button class="mams-button" :disabled="userPage <= 1 || userLoading || busy" @click="loadUsers(userPage - 1)">مستخدمون سابقون</button>
      <button class="mams-button" :disabled="!usersNext || userLoading || busy" @click="loadUsers(userPage + 1)">مستخدمون تالون</button>
      <span v-if="userError" role="alert">{{ userError }} <button class="mams-button" @click="loadUsers(userPage)">إعادة المحاولة</button></span>
    </div>
  </section>
  <div v-if="loaded" class="admin-end"><button class="mams-button mams-button-primary" :disabled="busy" @click="save">حفظ الصلاحيات المعروضة</button></div>
</template>
