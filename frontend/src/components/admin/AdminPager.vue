<script setup>
defineProps({ page: Number, count: Number, length: Number, next: Boolean, busy: Boolean })
defineEmits(['page'])
</script>
<template>
  <nav class="admin-pager" aria-label="صفحات النتائج">
    <span>{{ length ? `عرض ${(page - 1) * 50 + 1}–${(page - 1) * 50 + length} من ${count}` : `إجمالي النتائج: ${count}` }}</span>
    <div><button class="mams-button" :disabled="busy || page <= 1" @click="$emit('page', page - 1)">السابق</button> <span>{{ page }}</span> <button class="mams-button" :disabled="busy || !next" @click="$emit('page', page + 1)">التالي</button></div>
  </nav>
</template>
