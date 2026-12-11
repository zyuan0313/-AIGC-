<script setup lang="ts">
import { AudioLines, FileImage, FileVideo, X } from '@lucide/vue'
import type { Asset } from '../types'

const props = withDefaults(defineProps<{ asset: Asset; arkAssetsConfigured?: boolean }>(), { arkAssetsConfigured: false })
defineEmits<{ remove: []; retryArkAsset: [] }>()

function formatBytes(size: number) {
  return size < 1024 * 1024 ? `${Math.max(1, Math.round(size / 1024))} KB` : `${(size / 1024 / 1024).toFixed(1)} MB`
}

function arkStatus(status: Asset['ark_asset_status']) {
  return ({
    none: '未同步', queued: '等待入库', processing: '方舟处理中', active: '可用于视频',
    failed: '入库失败', deleting: '正在删除', delete_failed: '删除失败', deleted: '已清理',
  })[status]
}

function canRetry(asset: Asset) {
  return ['image', 'video', 'audio'].includes(asset.kind)
    && ['none', 'failed', 'deleted'].includes(asset.ark_asset_status)
}
</script>

<template>
  <div class="asset-tile">
    <span class="asset-thumb" :class="`thumb-${asset.kind}`">
      <img v-if="asset.kind === 'image' && asset.public_url" :src="asset.public_url" alt="" />
      <FileVideo v-else-if="asset.kind === 'video'" :size="17" />
      <AudioLines v-else-if="asset.kind === 'audio'" :size="17" />
      <FileImage v-else :size="17" />
    </span>
    <span class="asset-label"><strong>{{ asset.original_name }}</strong><small>{{ asset.kind === 'image' ? '图片' : asset.kind === 'video' ? '视频' : asset.kind === 'audio' ? '音频' : '文件' }} · {{ formatBytes(asset.size_bytes) }}</small></span>
    <span class="asset-order">@{{ asset.original_name }}</span>
    <span class="ark-asset-status" :class="`ark-${asset.ark_asset_status}`" :title="asset.ark_asset_error || undefined">{{ arkStatus(asset.ark_asset_status) }}</span>
    <button v-if="canRetry(asset)" class="ark-asset-button" type="button" :disabled="asset.storage_backend !== 'tos' || !props.arkAssetsConfigured" :title="asset.storage_backend !== 'tos' ? '先配置私有 TOS，再重新上传素材' : !props.arkAssetsConfigured ? '请先配置方舟素材库 AK/SK' : '重新同步到方舟素材库'" @click="$emit('retryArkAsset')">{{ asset.ark_asset_status === 'none' ? '同步到方舟' : asset.ark_asset_status === 'deleted' ? '重新入库' : '重试入库' }}</button>
    <button class="asset-remove" type="button" title="移除此参考文件" @click="$emit('remove')"><X :size="14" /></button>
  </div>
</template>
