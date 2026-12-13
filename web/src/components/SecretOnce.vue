<script setup>
import { ref } from 'vue'

defineProps({ label: String, value: String, note: String })
const copied = ref(false)
async function copy(v) {
  try {
    await navigator.clipboard.writeText(v)
    copied.value = true
    setTimeout(() => (copied.value = false), 1500)
  } catch {
    copied.value = false
  }
}
</script>

<template>
  <div class="secret">
    <div class="secret-label">{{ label }}</div>
    <div class="secret-row">
      <code>{{ value }}</code>
      <button type="button" @click="copy(value)">{{ copied ? 'Copied' : 'Copy' }}</button>
    </div>
    <p v-if="note" class="muted small">{{ note }}</p>
  </div>
</template>
