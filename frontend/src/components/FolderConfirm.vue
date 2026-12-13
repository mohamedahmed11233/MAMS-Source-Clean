<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
defineProps({ title: String, message: String, busy: Boolean })
const emit = defineEmits(['cancel', 'confirm'])
const dialog = ref(null), cancel = ref(null)
let opener
onMounted(async () => {
  opener = document.activeElement
  if (dialog.value.showModal) dialog.value.showModal()
  else dialog.value.setAttribute('open', '')
  await nextTick(); cancel.value?.focus()
})
onBeforeUnmount(() => {
  dialog.value?.close?.()
  if (opener?.isConnected) opener.focus()
})
</script>

<template>
  <dialog ref="dialog" class="folder-confirm" dir="rtl" aria-labelledby="folder-confirm-title" @cancel.prevent="!busy && emit('cancel')">
    <h2 id="folder-confirm-title">{{ title }}</h2><p>{{ message }}</p>
    <div class="project-actions">
      <button ref="cancel" type="button" class="mams-button" :disabled="busy" @click="emit('cancel')">رجوع</button>
      <button type="button" class="mams-button folder-danger" :disabled="busy" @click="emit('confirm')">{{ busy ? 'جارٍ التنفيذ…' : 'تأكيد' }}</button>
    </div>
  </dialog>
</template>
