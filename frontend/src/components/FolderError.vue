<script setup>
defineProps({ issue: { type: Object, required: true } })
defineEmits(['retry'])
</script>

<template>
  <div class="folder-error" role="alert">
    <p>{{ issue.message }}</p>
    <button class="mams-button" type="button" @click="$emit('retry')">إعادة المحاولة</button>
    <details><summary>تفاصيل</summary><code dir="ltr">{{ issue.path }} · {{ issue.status || '—' }}</code></details>
  </div>
</template>
