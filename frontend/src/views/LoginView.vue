<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { safeRedirect } from '../router'
import '../login-screen.css'
import BrandLogo from '../components/BrandLogo.vue'
import LoginCinema from '../components/LoginCinema.vue'
const username = ref(''), password = ref('')
const showPassword = ref(false), capsLock = ref(false)
const timecode = ref(null)
const titleCycle = ref(0)
let timecodeTimer

onMounted(() => {
  const started = performance.now()
  const frameDuration = 40
  const framesPerSecond = 1000 / frameDuration
  const motion = window.matchMedia?.('(prefers-reduced-motion: reduce)')
  timecodeTimer = window.setInterval(() => {
    if (document.hidden || motion?.matches || !timecode.value) return
    const frames = Math.floor((performance.now() - started) / frameDuration)
    const seconds = Math.floor(frames / framesPerSecond)
    titleCycle.value = Math.floor(seconds / 6)
    const timestamp = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60,
      seconds % 60, frames % framesPerSecond]
    timecode.value.textContent = timestamp.map(part => String(part).padStart(2, '0')).join(':')
  }, frameDuration)
})

onBeforeUnmount(() => window.clearInterval(timecodeTimer))
function checkCaps(event) { capsLock.value = Boolean(event.getModifierState?.('CapsLock')) }
const auth = useAuthStore(), router = useRouter(), route = useRoute()
async function submit() {
  if (auth.busy) return
  try { await auth.login(username.value, password.value); await router.push(safeRedirect(route.query.redirect ?? '/dashboard')) }
  catch { /* Store exposes an Arabic error. */ }
  finally { password.value = '' }
}
</script>

<template>
  <main class="login-screen" dir="rtl" lang="ar">
    <LoginCinema />
    <div class="veil" aria-hidden="true" />
    <header class="bar"><b>قياده المنطقه جـ</b><RouterLink to="/system-status">حالة النظام ←</RouterLink></header>
    <div class="stage">
    <form class="card" aria-labelledby="login-title" @submit.prevent="submit">
    <s v-for="corner in 4" :key="corner" aria-hidden="true" />
    <div class="ring"><BrandLogo class="login-brand" /></div>
    <h2 id="login-title">تسجيل الدخول</h2>
    <p class="sub">استخدم الحساب الذي أنشأه مدير النظام للوصول إلى مساحة عملك.</p>
    <p v-if="auth.unavailable" class="login-notice" role="alert">الخادم غير متاح حاليًا. يمكنك إعادة المحاولة.</p>
    <p v-if="auth.error" class="login-notice" role="alert">{{ auth.error }}</p>
      <label for="login-username">اسم المستخدم</label>
      <div class="f"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="8" r="4"/><path d="M4 21c0-4.4 3.6-7 8-7s8 2.6 8 7"/></svg><input id="login-username" v-model="username" name="username" autocomplete="username" dir="auto" required maxlength="150" :disabled="auth.busy" /></div>
      <label for="login-password">كلمة المرور</label>
      <div class="f"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="10" width="16" height="11" rx="2"/><path d="M8 10V7a4 4 0 018 0v3"/></svg><input id="login-password" v-model="password" name="password" :type="showPassword ? 'text' : 'password'" autocomplete="current-password" required maxlength="4096" :disabled="auth.busy" @keydown="checkCaps" @keyup="checkCaps" @blur="capsLock=false" /><button type="button" :aria-pressed="showPassword" :disabled="auth.busy" @click="showPassword=!showPassword">{{ showPassword ? 'إخفاء' : 'إظهار' }}</button></div>
      <div class="hint" aria-live="polite">{{ capsLock ? 'مفتاح Caps Lock مفعّل' : '' }}</div>
      <button class="go" type="submit" :disabled="auth.busy">{{ auth.busy ? 'جارٍ تسجيل الدخول…' : 'تسجيل الدخول' }}</button>
      <p class="foot">للحصول على حساب أو استعادة الوصول، تواصل مع مدير النظام.</p>
    </form>
    <section class="hero">
      <h1 :key="titleCycle"><span class="hero-word">مركز</span> <span class="hero-word">تجميع</span> <span class="hero-word">المعلومات</span></h1>
      <p>نظام إدارة الأصول الإعلامية: كل صورة وكل فيديو في مكانه، ومحفوظ ومؤمَّن.</p>
      <div class="vals"><span>الإيمان</span><span>اليقظة</span><span>المجد</span></div>
      <div :key="titleCycle" class="tl" aria-hidden="true" />
    </section>
    </div>
    <div class="rec" dir="ltr" aria-hidden="true">REC <span ref="timecode">00:00:00:00</span></div>
  </main>
</template>
