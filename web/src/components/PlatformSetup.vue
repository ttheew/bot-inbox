<script setup>
// Ready-to-copy steps for connecting a bot from one platform.
import { computed } from 'vue'
import { setupSteps } from '../platforms.js'
import CodeBlock from './CodeBlock.vue'
import Notice from './Notice.vue'

const props = defineProps({ platform: String, mcpUrl: String, token: String, handle: String })
const steps = computed(() => setupSteps(props.platform, { mcpUrl: props.mcpUrl, token: props.token, handle: props.handle }))
const numbered = computed(() => steps.value.filter((s) => !s.warn))
</script>

<template>
  <div class="setup">
    <Notice v-for="s in steps.filter((x) => x.warn)" :key="s.title" kind="warn" :title="s.title">{{ s.text }}</Notice>
    <ol class="steps setup-steps">
      <li v-for="(s, i) in numbered" :key="s.title">
        <span class="step-n">{{ i + 1 }}</span>
        <div class="step-main">
          <strong>{{ s.title }}</strong>
          <p>{{ s.text }}</p>
          <CodeBlock v-if="s.code" :code="s.code" :label="s.label" class="mt-1" />
        </div>
      </li>
    </ol>
  </div>
</template>
