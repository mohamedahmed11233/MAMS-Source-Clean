<script setup>
defineProps({ disabled: Boolean })
const password = defineModel('password', { default: '' })
const confirmation = defineModel('confirmation', { default: '' })
</script>

<template>
  <label class="field">كلمة المرور الجديدة<input v-model="password" type="password" autocomplete="new-password" minlength="8" maxlength="4096" required :disabled="disabled" /></label>
  <label class="field">تأكيد كلمة المرور<input v-model="confirmation" type="password" autocomplete="new-password" minlength="8" maxlength="4096" required :disabled="disabled" /></label>
  <p class="text-sm leading-7 text-slate-400">استخدم ٨ أحرف على الأقل. تجنب الكلمات الشائعة، والأرقام وحدها، وكلمات المرور القريبة من بيانات الحساب.</p>
</template>
