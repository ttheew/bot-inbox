<script setup>
import { ref } from 'vue'
import Icon from './Icon.vue'
const model = defineModel({ type: String, default: '' })
defineProps({ id: String, autocomplete: String, minlength: [Number, String], required: Boolean, describedby: String })
const shown = ref(false)
</script>

<template>
  <div class="input-group">
    <input :id="id" v-model="model" :type="shown ? 'text' : 'password'" :autocomplete="autocomplete" :minlength="minlength"
           :required="required" :aria-describedby="describedby" />
    <button type="button" class="btn ghost sm icon-only reveal" :aria-label="shown ? 'Hide password' : 'Show password'"
            :aria-pressed="shown" @click="shown = !shown"><Icon :name="shown ? 'eyeOff' : 'eye'" /></button>
  </div>
</template>
