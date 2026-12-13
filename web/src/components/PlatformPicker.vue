<script setup>
// "Where does this bot run?" as cards to pick from.
import { PLATFORMS } from '../platforms.js'
import Icon from './Icon.vue'

const model = defineModel({ type: String })
</script>

<template>
  <fieldset class="mb-0">
    <legend class="sr-only">Where the bot runs</legend>
    <div class="choices">
      <label v-for="(p, key) in PLATFORMS" :key="key" class="choice" :class="{ on: model === key }">
        <input v-model="model" type="radio" name="platform" :value="key" />
        <span class="ci"><Icon :name="p.icon" /></span>
        <span><strong>{{ p.label }}</strong><span class="desc">{{ p.desc }}</span>
          <span class="choice-tag" :class="{ warn: p.blocked }">{{ p.tag }}</span></span>
      </label>
    </div>
  </fieldset>
</template>
