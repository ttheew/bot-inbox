<script setup>
import CopyButton from './CopyButton.vue'
defineProps({ code: String, label: String })
</script>

<template>
  <div class="codeblock">
    <pre :aria-label="label"><code>{{ code }}</code></pre>
    <CopyButton :value="code" small />
  </div>
</template>
