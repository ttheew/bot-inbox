<script setup>
import { ref } from 'vue'
import Icon from './Icon.vue'
const props = defineProps({ value: String, label: { type: String, default: 'Copy' }, small: Boolean })
const copied = ref(false)
async function copy() {
  try {
    await navigator.clipboard.writeText(props.value)
    copied.value = true
    setTimeout(() => (copied.value = false), 1600)
  } catch {
    copied.value = false
  }
}
</script>

<template>
  <button type="button" class="btn" :class="{ sm: small }" @click="copy">
    <Icon :name="copied ? 'check' : 'copy'" />{{ copied ? 'Copied' : label }}
    <span class="sr-only" aria-live="polite">{{ copied ? 'Copied to clipboard' : '' }}</span>
  </button>
</template>
