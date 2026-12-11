<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { AtSign, FileImage, Paperclip } from '@lucide/vue'
import type { Asset } from '../types'

const props = withDefaults(defineProps<{
  modelValue: string
  assets: Asset[]
  placeholder?: string
  rows?: number
  title?: string
  hint?: string
}>(), { rows: 6, title: '描述你想做的画面', hint: '像给同事讲需求一样写就行，人物、动作、场景、氛围和不能改的内容都可以写。' })
const emit = defineEmits<{ 'update:modelValue': [value: string] }>()
const input = ref<HTMLTextAreaElement>()
const query = ref<string | null>(null)
const caretIndex = ref(0)
const matches = computed(() => props.assets.filter((asset) => asset.original_name.toLowerCase().includes((query.value ?? '').toLowerCase())).slice(0, 6))

function onInput(event: Event) {
  const target = event.target as HTMLTextAreaElement
  emit('update:modelValue', target.value)
  caretIndex.value = target.selectionStart
  const prefix = target.value.slice(0, target.selectionStart)
  const match = prefix.match(/@([^\s@]*)$/)
  query.value = match ? match[1] : null
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Escape') query.value = null
  if (event.key === 'Enter' && query.value !== null && matches.value.length) {
    event.preventDefault()
    insertAsset(matches.value[0])
  }
}

async function insertAsset(asset: Asset) {
  const value = props.modelValue
  const prefix = value.slice(0, caretIndex.value)
  const suffix = value.slice(caretIndex.value)
  const match = prefix.match(/@([^\s@]*)$/)
  if (!match) return
  const marker = `@${asset.original_name}`
  const next = `${prefix.slice(0, match.index)}${marker} ${suffix}`
  emit('update:modelValue', next)
  query.value = null
  await nextTick()
  const pos = `${prefix.slice(0, match.index)}${marker} `.length
  input.value?.focus()
  input.value?.setSelectionRange(pos, pos)
}
</script>

<template>
  <section class="composer-card">
    <div class="section-heading">
      <div class="section-icon"><AtSign :size="17" /></div>
      <div>
        <h3>{{ title }}</h3>
        <p>{{ hint }}</p>
      </div>
    </div>
    <div class="composer-input-wrap">
      <textarea
        ref="input"
        :value="modelValue"
        :rows="rows"
        :placeholder="placeholder || '例如：一只陶瓷杯放在晨光里的木桌上，镜头从杯口缓缓推近……'"
        @input="onInput"
        @keydown="onKeydown"
      />
      <div v-if="query !== null && assets.length" class="mention-menu">
        <span class="mention-label">插入参考文件</span>
        <button v-for="asset in matches" :key="asset.id" type="button" @mousedown.prevent="insertAsset(asset)">
          <FileImage v-if="asset.kind === 'image'" :size="15" />
          <Paperclip v-else :size="15" />
          {{ asset.original_name }}
        </button>
        <span v-if="!matches.length" class="mention-empty">没有找到文件</span>
      </div>
    </div>
    <div v-if="assets.length" class="attached-files">
      <span class="attached-label">可用参考</span>
      <span v-for="(asset, index) in assets" :key="asset.id" class="file-chip">
        <span class="chip-index">{{ index + 1 }}</span>
        @{{ asset.original_name }}
      </span>
      <span class="mention-tip">在上方输入 @ 可插入文件名</span>
    </div>
  </section>
</template>
