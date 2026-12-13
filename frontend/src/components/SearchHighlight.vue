<script setup>
import { computed } from 'vue'
const props = defineProps({ text: { type: String, default: '' }, query: { type: String, default: '' } })
// Text interpolation escapes both filenames and terms; no server HTML is rendered.
const pieces = computed(() => {
  const terms = props.query.match(/[\p{L}\p{N}_]+/gu)?.filter(term => !['OR'].includes(term)).slice(0, 20) || []
  if (!terms.length) return [{ text: props.text, match: false }]
  const escaped = terms.map(term => term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
  const expression = new RegExp(`(${escaped.join('|')})`, 'giu')
  return props.text.split(expression).map((text, index) => ({ text, match: index % 2 === 1 }))
})
</script>
<template><template v-for="(piece, index) in pieces" :key="index"><mark v-if="piece.match" class="rounded bg-amber-300 px-0.5 text-slate-950">{{ piece.text }}</mark><template v-else>{{ piece.text }}</template></template></template>
