<script setup>
import { onMounted, reactive, ref } from 'vue'
import { useAuthStore } from '../stores/auth'
import { api, formError, roleLabels, setCsrfToken } from '../services/api'
import PasswordFields from '../components/PasswordFields.vue'
import '../account-status.css'
const auth = useAuthStore()
const form = reactive({ first_name: '', last_name: '', email: '' })
const oldPassword = ref(''), password = ref(''), confirmation = ref('')
const loading = ref(true), loaded = ref(false), busy = ref(false), error = ref(''), notice = ref('')
async function load() {
  loading.value = true; loaded.value = false; error.value = ''
  try { const { data } = await api.get('auth/profile/'); auth.user = data; Object.assign(form, { first_name: data.first_name, last_name: data.last_name, email: data.email }); loaded.value = true }
  catch (e) { error.value = formError(e) }
  finally { loading.value = false }
}
async function saveProfile() {
  if (busy.value) return
  busy.value = true; error.value = ''; notice.value = ''
  try { const { data } = await api.patch('auth/profile/', form); auth.user = data; notice.value = 'تم حفظ بيانات الحساب.' }
  catch (e) { error.value = formError(e) }
  finally { busy.value = false }
}
async function changePassword() {
  error.value = ''; notice.value = ''
  if (password.value !== confirmation.value) { error.value = 'كلمتا المرور غير متطابقتين.'; return }
  if (busy.value) return
  busy.value = true
  try {
    const { data } = await api.post('auth/password/', { old_password: oldPassword.value, new_password: password.value, new_password_confirm: confirmation.value })
    setCsrfToken(data.csrfToken); notice.value = 'تم تغيير كلمة المرور. تبقى جلستك الحالية متصلة.'
  } catch (e) { error.value = formError(e) }
  finally { busy.value = false; oldPassword.value = ''; password.value = ''; confirmation.value = '' }
}
onMounted(load)
</script>

<template>
  <section class="account-status-page" aria-labelledby="profile-title">
  <header class="account-status-heading"><div><h1 id="profile-title">حسابي</h1><p>إدارة بياناتك الشخصية وكلمة المرور.</p></div></header>
  <div v-if="!loading && loaded && auth.user" class="account-status-card account-identity"><div><strong dir="auto">{{ [auth.user.first_name, auth.user.last_name].filter(Boolean).join(' ') || auth.user.username }}</strong><span dir="auto">{{ auth.user.username }}</span></div><span class="account-role">{{ roleLabels[auth.user.role] }}</span></div>
  <p v-if="loading" role="status">جارٍ تحميل الحساب…</p>
  <p v-if="error" role="alert" class="account-status-notice is-error">{{ error }} <button class="mams-button" :disabled="busy" @click="load">إعادة التحميل</button></p>
  <p v-if="notice" role="status" class="account-status-notice is-success">{{ notice }}</p>
  <div v-if="!loading && loaded && auth.user" class="account-status-columns">
    <form class="account-status-card account-form" aria-labelledby="profile-personal-title" @submit.prevent="saveProfile">
      <header><h2 id="profile-personal-title">البيانات الشخصية</h2></header>
      <label class="field">الاسم الأول<input v-model="form.first_name" autocomplete="given-name" maxlength="150" :disabled="busy" /></label>
      <label class="field">اسم العائلة<input v-model="form.last_name" autocomplete="family-name" maxlength="150" :disabled="busy" /></label>
      <label class="field">البريد الإلكتروني<input v-model="form.email" type="email" autocomplete="email" maxlength="254" dir="ltr" :disabled="busy" /></label>
      <footer><button class="mams-button mams-button-primary" :disabled="busy">حفظ البيانات</button></footer>
    </form>
    <form class="account-status-card account-form" aria-labelledby="profile-password-title" @submit.prevent="changePassword">
      <header><h2 id="profile-password-title">تغيير كلمة المرور</h2></header>
      <label class="field">كلمة المرور الحالية<input v-model="oldPassword" type="password" autocomplete="current-password" required :disabled="busy" /></label>
      <PasswordFields v-model:password="password" v-model:confirmation="confirmation" :disabled="busy" />
      <footer><button class="mams-button mams-button-primary" :disabled="busy">تغيير كلمة المرور</button></footer>
    </form>
  </div>
  </section>
</template>
