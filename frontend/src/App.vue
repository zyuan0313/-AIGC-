<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import {
  AlertCircle, ArrowDownToLine, ArrowRight, BadgeCheck, Check, ChevronDown, CircleHelp,
  Clapperboard, Clock3, Copy, Film, Heart, Image as ImageIcon, LoaderCircle,
  MessageSquareText, Paperclip, Search, Send, Settings2, ShieldCheck, Sparkles, Upload, WandSparkles, X,
} from '@lucide/vue'
import PromptComposer from './components/PromptComposer.vue'
import AssetTile from './components/AssetTile.vue'
import { api } from './api'
import type { Asset, Health, Job, Output, RequestLookup, WorkOrder } from './types'

type TabKey = 'requirements' | 'image' | 'video-full' | 'optimization' | 'video-sample' | 'excellent' | 'badcase'
const tabs = [
  { key: 'requirements', label: '需求理解', icon: CircleHelp },
  { key: 'image', label: '生图', icon: ImageIcon },
  { key: 'video-full', label: '生视频 · 正片', icon: Clapperboard },
  { key: 'optimization', label: '效果优化', icon: WandSparkles },
  { key: 'video-sample', label: '生视频 · 样片', icon: Film },
  { key: 'excellent', label: '优秀 case', icon: Heart },
  { key: 'badcase', label: 'Badcase', icon: AlertCircle },
] as const

const activeTab = ref<TabKey>('requirements')
const health = ref<Health | null>(null)
const pageError = ref('')
const pageNotice = ref('')
const loading = ref(false)
const jobs = ref<Job[]>([])
const reqKind = ref<'image' | 'video'>('image')
const reqHasReferences = ref<boolean | null>(null)
const reqBrief = ref('')
const reqAssets = ref<Asset[]>([])
const reqBusy = ref(false)
const reqJob = ref<Job | null>(null)
const reqWarnings = ref<string[]>([])
const workOrder = ref<WorkOrder | null>(null)
const generationPrompt = ref('')
const generationAssets = ref<Asset[]>([])
const noAssets: Asset[] = []
const generationBusy = ref(false)
const uploadBusy = ref(false)
const imageParams = reactive({ aspect_ratio: '1:1', resolution: '1K', count: 1, style_strength: 70 })
const videoParams = reactive({ aspect_ratio: '16:9', resolution: '720p', duration: 5, watermark: false })
const imageFilePicker = ref<HTMLInputElement | null>(null)
const reqFilePicker = ref<HTMLInputElement | null>(null)
const caseItems = ref<Output[]>([])
const selectedCase = ref<Output | null>(null)
const reviewNotes = reactive<Record<string, string>>({})
const requestIdInput = ref('')
const lookupResult = ref<RequestLookup | null>(null)
const lookupBusy = ref(false)
const optimizeDirection = ref('')
const optimizedJob = ref<Job | null>(null)
const optimizeBusy = ref(false)
const arkAssetPolls = new Set<string>()

const isVideoTab = computed(() => activeTab.value === 'video-full' || activeTab.value === 'video-sample')
const visibleJobs = computed(() => jobs.value.filter((job) => {
  if (activeTab.value === 'image') return job.kind === 'image'
  if (activeTab.value === 'video-full') return job.kind === 'video' && job.video_mode === 'full'
  if (activeTab.value === 'video-sample') return job.kind === 'video' && job.video_mode === 'sample'
  return false
}))
const canCallArk = computed(() => health.value?.ark_configured === true)
const canUploadAssets = computed(() => health.value?.tos_configured === true && health.value?.ark_asset_library_configured === true)

function mediaSrc(url: string) {
  return url
}

function formatDate(value: string | null | undefined) {
  if (!value) return '—'
  return new Intl.DateTimeFormat('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }).format(new Date(value))
}

function formatDuration(value: number | null | undefined) {
  if (value == null) return '—'
  return value < 1000 ? `${value} ms` : `${(value / 1000).toFixed(1)} 秒`
}

function setVideoResolution(event: Event) {
  videoParams.resolution = (event.target as HTMLSelectElement).value
}

function promptPreview(value: string) {
  const cleaned = value.trim().replace(/\s+/g, ' ')
  return cleaned.length > 112 ? `${cleaned.slice(0, 112)}…` : cleaned || '（没有提示词）'
}

function statusLabel(status: Job['status']) {
  return ({ queued: '排队中', running: '生成中', succeeded: '已完成', failed: '需要处理' })[status]
}

function orderedAssets(assets: Asset[], prompt: string) {
  return [...assets].sort((a, b) => {
    const aAt = prompt.indexOf(`@${a.original_name}`)
    const bAt = prompt.indexOf(`@${b.original_name}`)
    if (aAt < 0 && bAt < 0) return assets.indexOf(a) - assets.indexOf(b)
    if (aAt < 0) return 1
    if (bAt < 0) return -1
    return aAt - bAt
  })
}

async function loadHealth() {
  try { health.value = await api.health() }
  catch { health.value = null }
}

async function loadJobs() {
  try { jobs.value = await api.jobs() }
  catch (error) { pageError.value = error instanceof Error ? error.message : '暂时无法读取生成记录。' }
}

async function loadCases(kind: 'excellent' | 'badcase') {
  loading.value = true
  try {
    caseItems.value = await api.cases(kind)
    if (selectedCase.value && !caseItems.value.some((item) => item.id === selectedCase.value?.id)) selectedCase.value = null
  } catch (error) {
    pageError.value = error instanceof Error ? error.message : '暂时无法读取案例。'
  } finally { loading.value = false }
}

async function loadPageData() {
  pageError.value = ''
  if (activeTab.value === 'excellent' || activeTab.value === 'badcase') await loadCases(activeTab.value)
  if (activeTab.value === 'image' || isVideoTab.value) await loadJobs()
}

watch(activeTab, () => { void loadPageData() })

async function uploadFiles(files: File[], destination: 'requirements' | 'generation') {
  if (!files.length) return
  pageError.value = ''
  uploadBusy.value = true
  try {
    const uploaded = await api.upload(files)
    if (destination === 'requirements') reqAssets.value.push(...uploaded)
    else generationAssets.value.push(...uploaded)
    pageNotice.value = `已添加 ${uploaded.length} 个参考文件，并自动提交方舟素材预处理。`
    uploaded.filter((asset) => ['queued', 'processing'].includes(asset.ark_asset_status)).forEach((asset) => void pollArkAsset(asset.id))
  } catch (error) {
    pageError.value = error instanceof Error ? error.message : '上传没有成功，请再试一次。'
  } finally {
    uploadBusy.value = false
  }
}

async function addFiles(event: Event, destination: 'requirements' | 'generation') {
  const input = event.target as HTMLInputElement
  if (!input.files?.length) return
  await uploadFiles(Array.from(input.files), destination)
  input.value = ''
}

function dropFiles(event: DragEvent, destination: 'requirements' | 'generation') {
  event.preventDefault()
  if (event.dataTransfer?.files.length) void uploadFiles(Array.from(event.dataTransfer.files), destination)
}

function mergeAsset(updated: Asset) {
  reqAssets.value = reqAssets.value.map((asset) => asset.id === updated.id ? updated : asset)
  generationAssets.value = generationAssets.value.map((asset) => asset.id === updated.id ? updated : asset)
}

async function removeAsset(assetId: string) {
  pageError.value = ''
  try {
    await api.deleteAsset(assetId)
    reqAssets.value = reqAssets.value.filter((asset) => asset.id !== assetId)
    generationAssets.value = generationAssets.value.filter((asset) => asset.id !== assetId)
    pageNotice.value = '参考素材已移除；对应的方舟素材也已同步清理或安排清理。'
  } catch (error) {
    pageError.value = error instanceof Error ? error.message : '素材没有移除，请稍后重试。'
  }
}

async function pollArkAsset(assetId: string) {
  if (arkAssetPolls.has(assetId)) return
  arkAssetPolls.add(assetId)
  try {
    for (let attempt = 0; attempt < 240; attempt += 1) {
      await new Promise((resolve) => window.setTimeout(resolve, 3000))
      const updated = await api.asset(assetId)
      mergeAsset(updated)
      if (['active', 'failed', 'deleted', 'delete_failed'].includes(updated.ark_asset_status)) {
        pageNotice.value = updated.ark_asset_status === 'active'
          ? `${updated.original_name} 已完成方舟预处理，可以用于生视频。`
          : updated.ark_asset_status === 'failed'
            ? `${updated.original_name} 未能完成方舟预处理：${updated.ark_asset_error || '请检查素材后重试。'}`
            : `${updated.original_name} 的方舟素材状态：${updated.ark_asset_status}`
        return
      }
    }
    pageNotice.value = '素材仍在方舟处理中；等状态显示“可用于视频”后再提交生视频。'
  } catch (error) {
    pageError.value = error instanceof Error ? error.message : '暂时无法读取方舟素材状态。'
  } finally {
    arkAssetPolls.delete(assetId)
  }
}

async function retryArkAsset(assetId: string) {
  pageError.value = ''
  try {
    const updated = await api.retryArkAsset(assetId)
    mergeAsset(updated)
    pageNotice.value = `${updated.original_name} 已重新提交方舟处理。`
    void pollArkAsset(assetId)
  } catch (error) {
    pageError.value = error instanceof Error ? error.message : '重新同步方舟素材失败。'
  }
}

function chooseReqKind(kind: 'image' | 'video') {
  reqKind.value = kind
  reqHasReferences.value = null
  reqAssets.value = []
  reqJob.value = null
  reqWarnings.value = []
}

async function analyzeRequirement() {
  if (!reqBrief.value.trim()) {
    pageError.value = '先写下客户的需求，哪怕只有一句话也可以。'
    return
  }
  if (reqHasReferences.value === null) {
    pageError.value = '再告诉我有没有客户给的参考文件。'
    return
  }
  reqBusy.value = true
  pageError.value = ''
  reqJob.value = null
  try {
    const result = await api.analyze({
      brief: reqBrief.value.trim(), kind: reqKind.value, has_references: reqHasReferences.value,
      reference_asset_ids: orderedAssets(reqAssets.value, reqBrief.value).map((asset) => asset.id),
    })
    workOrder.value = result.work_order
    reqJob.value = result.job
    reqWarnings.value = result.warnings
    pageNotice.value = '需求梳理完成。确认内容后，再把提示词带到制作页面。'
  } catch (error) {
    pageError.value = error instanceof Error ? error.message : '需求理解没有成功，请检查网络和模型配置。'
  } finally { reqBusy.value = false }
}

async function useRequirementPlan() {
  if (!reqJob.value) return
  const kind = reqKind.value
  generationPrompt.value = reqJob.value.result_text
  generationAssets.value = [...reqAssets.value]
  activeTab.value = kind === 'image' ? 'image' : 'video-sample'
  await navigator.clipboard?.writeText(reqJob.value.result_text).catch(() => undefined)
  pageNotice.value = '方案已带入制作页并复制到剪贴板，你可以再检查、调整后生成。'
}

async function submitGeneration() {
  const kind = isVideoTab.value ? 'video' : 'image'
  if (!generationPrompt.value.trim()) {
    pageError.value = '先写下你要生成什么。可以把需求理解里的方案带过来再修改。'
    return
  }
  if (!canCallArk.value) {
    pageError.value = '方舟 API Key 还没配置。请在项目根目录 .env 的 ARK_API_KEY 填入密钥并重启后端。'
    return
  }
  generationBusy.value = true
  pageError.value = ''
  try {
    const assets = orderedAssets(generationAssets.value, generationPrompt.value)
    const result = await api.createGeneration({
      kind,
      prompt: generationPrompt.value.trim(),
      parameters: kind === 'image' ? { ...imageParams } : {
        ...videoParams,
        resolution: activeTab.value === 'video-sample' ? '480p' : videoParams.resolution,
        draft: activeTab.value === 'video-sample',
      },
      reference_asset_ids: assets.map((asset) => asset.id),
      video_mode: kind === 'video' ? activeTab.value === 'video-sample' ? 'sample' : 'full' : undefined,
      work_order_id: workOrder.value?.id,
    })
    jobs.value = [result, ...jobs.value.filter((job) => job.id !== result.id)]
    pageNotice.value = '任务已开始。每个结果都需要人工选择“合格”或“不合格”。'
    void pollJob(result.id)
  } catch (error) {
    pageError.value = error instanceof Error ? error.message : '任务没有提交成功，请稍后再试。'
  } finally { generationBusy.value = false }
}

async function pollJob(id: string) {
  for (let attempt = 0; attempt < 360; attempt += 1) {
    await new Promise((resolve) => window.setTimeout(resolve, 2500))
    try {
      const latest = await api.getJob(id)
      jobs.value = [latest, ...jobs.value.filter((job) => job.id !== latest.id)]
      if (latest.status === 'succeeded' || latest.status === 'failed') {
        await loadHealth()
        if (latest.status === 'failed') pageError.value = latest.error_message || '生成没有完成，请查看请求记录。'
        else pageNotice.value = '生成完成。检查每个结果后选择是否合格。'
        return
      }
    } catch {
      // A brief local-network interruption should not stop polling the persisted job.
    }
  }
}

async function reviewOutput(output: Output, review: 'qualified' | 'unqualified') {
  try {
    const updated = await api.review(output.id, review, reviewNotes[output.id] || '')
    jobs.value = jobs.value.map((job) => ({ ...job, outputs: job.outputs.map((item) => item.id === updated.id ? updated : item) }))
    try {
      const latestAssets = await api.assets()
      latestAssets.forEach(mergeAsset)
    } catch { /* Review is saved even if the asset refresh is temporarily unavailable. */ }
    if (activeTab.value === 'excellent' || activeTab.value === 'badcase') await loadCases(activeTab.value)
    pageNotice.value = review === 'qualified' ? '已标记合格，并自动收入优秀 case。' : '已标记不合格，并自动收入 Badcase。'
  } catch (error) {
    pageError.value = error instanceof Error ? error.message : '审核状态保存失败。'
  }
}

async function searchRequest() {
  if (!requestIdInput.value.trim()) {
    pageError.value = '请粘贴结果卡片上的 request ID。'
    return
  }
  lookupBusy.value = true
  pageError.value = ''
  lookupResult.value = null
  optimizedJob.value = null
  try { lookupResult.value = await api.lookup(requestIdInput.value.trim()) }
  catch (error) { pageError.value = error instanceof Error ? error.message : '没有找到这条记录。' }
  finally { lookupBusy.value = false }
}

async function optimize() {
  if (!requestIdInput.value.trim() || !optimizeDirection.value.trim()) {
    pageError.value = '请先搜索 request ID，再写下你想调整的地方。'
    return
  }
  optimizeBusy.value = true
  pageError.value = ''
  try {
    const result = await api.optimize(requestIdInput.value.trim(), optimizeDirection.value.trim())
    optimizedJob.value = result.job
    pageNotice.value = '新提示词已生成，请先核对内容，再决定是否重新生成。'
  } catch (error) { pageError.value = error instanceof Error ? error.message : '提示词优化失败。' }
  finally { optimizeBusy.value = false }
}

async function copyText(value: string) {
  try {
    await navigator.clipboard.writeText(value)
    pageNotice.value = '已复制到剪贴板。'
  } catch { pageError.value = '浏览器没有授予剪贴板权限，请手动选中复制。' }
}

function showCase(item: Output) {
  selectedCase.value = item
}

onMounted(() => {
  void loadHealth()
  void loadPageData()
})

onBeforeUnmount(() => {
  // Generation continues on the server after the browser tab is closed.
})
</script>

<template>
  <div class="app-shell">
    <header class="top-header">
      <a class="brand" href="#" @click.prevent="activeTab = 'requirements'">
        <span class="brand-mark"><Sparkles :size="19" /></span>
        <span class="brand-copy"><strong>灵感工坊</strong><small>AIGC 接单助手</small></span>
      </a>
      <div class="header-actions">
        <div class="integration-pill" :class="health?.database === 'connected' ? 'is-connected' : 'is-offline'">
          <span class="status-dot"></span>{{ health?.database === 'connected' ? '本地数据已连接' : '正在连接数据' }}
        </div>
        <button class="text-button" type="button" title="首次使用说明" @click="pageNotice = '先在需求理解里把客户的话说清楚，再把确认过的方案带到生成页。每条结果要人工检查。'">
          <CircleHelp :size="17" /><span>使用帮助</span>
        </button>
      </div>
    </header>

    <nav class="tab-rail" aria-label="工作区">
      <button v-for="tab in tabs" :key="tab.key" class="tab-button" :class="{ active: activeTab === tab.key }" type="button" @click="activeTab = tab.key">
        <component :is="tab.icon" :size="17" :stroke-width="activeTab === tab.key ? 2.2 : 1.8" />
        <span>{{ tab.label }}</span>
        <span v-if="tab.key === 'badcase' && activeTab === tab.key" class="tab-count">{{ caseItems.length }}</span>
      </button>
      <div class="rail-spacer"></div>
      <div class="rail-tip"><ShieldCheck :size="15" />结果由你确认</div>
    </nav>

    <main class="main-content">
      <div class="page-heading">
        <div>
          <div class="eyebrow">MAKE CLIENT BRIEFS WORK FOR YOU</div>
          <h1>{{ tabs.find((tab) => tab.key === activeTab)?.label }}</h1>
          <p v-if="activeTab === 'requirements'">把客户的想法变成可执行方案，哪里不确定，我们会提醒你先确认。</p>
          <p v-else-if="activeTab === 'image'">先出图看方向，满意后再交付。每一张图都能单独审核和复盘。</p>
          <p v-else-if="isVideoTab">先用样片确认节奏和画面，再投入正片制作。</p>
          <p v-else-if="activeTab === 'optimization'">按 request ID 找回原始提示词和参数，再针对问题优化。</p>
          <p v-else>按每条结果查看提示词、参数、请求编号和审核记录。</p>
        </div>
        <div class="model-chip" v-if="health">
          <span class="model-led"></span>
          <span>{{ activeTab === 'image' ? health.models.image : activeTab === 'video-sample' ? health.models.video_sample : activeTab === 'video-full' ? health.models.video : health.models.responses }}</span>
        </div>
      </div>

      <div v-if="pageError" class="notice notice-error" role="alert"><AlertCircle :size="18" /><span>{{ pageError }}</span><button type="button" @click="pageError = ''"><X :size="16" /></button></div>
      <div v-if="pageNotice" class="notice notice-success" role="status"><Check :size="18" /><span>{{ pageNotice }}</span><button type="button" @click="pageNotice = ''"><X :size="16" /></button></div>

      <section v-if="!canCallArk && activeTab !== 'excellent' && activeTab !== 'badcase'" class="setup-banner">
        <div class="setup-icon"><Settings2 :size="19" /></div>
        <div><strong>还差一步：配置方舟 API Key</strong><p>在项目根目录的 <code>.env</code> 中填写 <code>ARK_API_KEY</code> 后重启，就可以开始理解需求和生成内容。</p></div>
        <span class="setup-state">模型暂未连接</span>
      </section>

      <template v-if="activeTab === 'requirements'">
        <div class="step-strip">
          <span class="step-number">01</span><span>告诉我这单要做什么</span><span class="step-line"></span>
          <span class="step-number muted">02</span><span class="step-muted">确认方案</span><span class="step-line"></span>
          <span class="step-number muted">03</span><span class="step-muted">开始制作</span>
        </div>
        <div class="requirement-layout">
          <section class="panel requirement-panel">
            <div class="panel-title-row">
              <div><div class="kicker">START WITH A BRIEF</div><h2>先把客户的话说清楚</h2><p class="muted-copy">不用会写提示词。照着客户的原话整理，信息不全也可以先发给我看。</p></div>
              <span class="required-pill"><span></span>人工确认后再生成</span>
            </div>

            <div class="choice-block">
              <div class="field-label"><span>这次要交付什么？</span><small>选择后会给你不同的制作方案</small></div>
              <div class="choice-row">
                <button type="button" class="choice-card" :class="{ selected: reqKind === 'image' }" @click="chooseReqKind('image')"><span class="choice-icon"><ImageIcon :size="20" /></span><span><strong>生图需求</strong><small>商品图、海报、插画等</small></span><span class="choice-check"><Check :size="14" /></span></button>
                <button type="button" class="choice-card" :class="{ selected: reqKind === 'video' }" @click="chooseReqKind('video')"><span class="choice-icon"><Clapperboard :size="20" /></span><span><strong>生视频需求</strong><small>短片、广告、镜头片段等</small></span><span class="choice-check"><Check :size="14" /></span></button>
              </div>
            </div>

            <div class="choice-block">
              <div class="field-label"><span>客户给了参考文件吗？</span><small>比如商品照片、风格图或视频</small></div>
              <div class="segmented-control">
                <button type="button" :class="{ selected: reqHasReferences === true }" @click="reqHasReferences = true"><Paperclip :size="15" />有参考文件</button>
                <button type="button" :class="{ selected: reqHasReferences === false }" @click="{ reqHasReferences = false; reqAssets = [] }"><X :size="15" />没有参考文件</button>
              </div>
            </div>

            <div v-if="reqHasReferences" class="upload-section">
              <input ref="reqFilePicker" class="hidden-input" type="file" accept="image/*,video/*,audio/*" multiple @change="addFiles($event, 'requirements')" />
              <button class="drop-zone compact-drop" type="button" :disabled="uploadBusy || !canUploadAssets" @click="reqFilePicker?.click()" @dragover.prevent @drop="dropFiles($event, 'requirements')">
                <span class="upload-glyph"><Upload :size="19" /></span><span><strong>{{ uploadBusy ? '正在上传…' : '添加客户给的文件' }}</strong><small>支持图片、视频和音频，文件会显示在这里</small></span><ArrowDownToLine :size="18" class="drop-arrow" />
              </button>
              <div v-if="reqAssets.length" class="asset-list">
                <AssetTile v-for="asset in reqAssets" :key="asset.id" :asset="asset" :ark-assets-configured="health?.ark_asset_library_configured ?? false" @remove="removeAsset(asset.id)" @retry-ark-asset="retryArkAsset(asset.id)" />
              </div>
              <p v-if="!canUploadAssets" class="inline-warning"><AlertCircle :size="14" />上传素材前，请先在项目根目录 .env 配好方舟素材 AK/SK 和私有 TOS，然后重启服务。</p>
              <p class="inline-help"><ShieldCheck :size="14" />图片、视频和音频会自动同步到方舟素材资产库；请确保你有权使用这些素材。</p>
              <p v-if="reqKind === 'video'" class="inline-help"><CircleHelp :size="14" />视频画面可以作为参考；当前模型不理解音频，重要对白请写在需求里。</p>
            </div>

            <div class="choice-block brief-block">
              <PromptComposer v-model="reqBrief" :assets="reqAssets" :rows="5" title="客户是怎么描述的？" hint="可以粘贴客户原话，也可以自己简单总结。输入 @ 可以引用已上传文件。" placeholder="例如：想做一张夏天感觉的气泡水产品图，年轻一点，主色调是蓝绿色。产品包装不要改，准备发小红书。" />
              <div class="input-footer"><span>{{ reqBrief.length }} 字 · 不知道怎么写？把客户原话贴进来就好</span><button class="primary-button" type="button" :disabled="reqBusy || !canCallArk" @click="analyzeRequirement"><LoaderCircle v-if="reqBusy" class="spin" :size="16" /><Send v-else :size="16" />{{ reqBusy ? '正在整理需求…' : '帮我理清这单' }}</button></div>
            </div>
            <p class="privacy-note"><ShieldCheck :size="15" />每个方案都会保存在本地项目数据库，方便你查回和复盘。</p>
          </section>

          <aside class="side-column">
            <section class="guide-card">
              <div class="guide-header"><span class="guide-spark"><Sparkles :size="16" /></span><span>新手小贴士</span></div>
              <h3>先确认清楚，再花钱生成</h3>
              <p>先让客户确认主体、用途、画面比例和不能改的地方。方向确定了，再开始生图或视频，少走返工。</p>
              <div class="guide-rule"><span>1</span>需求不全时先问，不要猜</div>
              <div class="guide-rule"><span>2</span>方案确认后再做正式成品</div>
              <div class="guide-rule"><span>3</span>每条结果都要人工检查</div>
            </section>
            <section class="progress-card">
              <div class="progress-top"><div><small>本单进度</small><strong>{{ workOrder ? '方案已整理' : '还没开始' }}</strong></div><span class="progress-icon"><MessageSquareText :size="17" /></span></div>
              <div class="progress-track"><i :class="{ done: !!workOrder }"></i></div>
              <div class="progress-labels"><span>需求</span><span>制作</span><span>审核</span></div>
              <div v-if="workOrder" class="order-id">订单编号 · {{ workOrder.id.slice(0, 8).toUpperCase() }}</div>
            </section>
          </aside>
        </div>

        <section v-if="reqJob?.result_text" class="panel answer-panel">
          <div class="answer-heading"><span class="answer-avatar"><Sparkles :size="17" /></span><div><div class="kicker">YOUR WORK PLAN</div><h2>这单可以这样做</h2></div><span class="confirm-badge"><BadgeCheck :size="16" />先和客户确认再生成</span></div>
          <div v-for="warning in reqWarnings" :key="warning" class="inline-warning"><AlertCircle :size="16" />{{ warning }}</div>
          <pre class="answer-content">{{ reqJob.result_text }}</pre>
          <div class="answer-actions"><span class="request-ref">Request ID · {{ reqJob.request_id || '已记录' }}</span><div><button class="secondary-button" type="button" @click="copyText(reqJob.result_text)"><Copy :size="15" />复制方案</button><button class="primary-button" type="button" @click="useRequirementPlan"><ArrowRight :size="16" />带去制作页</button></div></div>
        </section>
      </template>

      <template v-else-if="activeTab === 'image' || isVideoTab">
        <div class="generation-layout">
          <section class="panel generation-panel">
            <div class="panel-title-row">
              <div><div class="kicker">{{ isVideoTab ? 'VIDEO WORKSPACE' : 'IMAGE WORKSPACE' }}</div><h2>{{ isVideoTab ? activeTab === 'video-sample' ? '先做一段样片' : '制作视频正片' : '把画面描述给我' }}</h2><p class="muted-copy">{{ isVideoTab ? '分镜、动作和镜头运动写具体些，生成会更接近你的想法。' : '说清楚主体、场景和用途；细节可以先从需求理解方案里带过来。' }}</p></div>
              <span class="mode-label"><span class="mode-dot"></span>{{ isVideoTab ? activeTab === 'video-sample' ? 'Draft 样片 · 固定 480p' : '正片模式' : '图片生成' }}</span>
            </div>
            <div class="field-label upload-label"><span>参考素材 <small>（可选）</small></span><small>点文件名引用，前端会按引用顺序发给模型</small></div>
            <input ref="imageFilePicker" class="hidden-input" type="file" accept="image/*,video/*,audio/*" multiple @change="addFiles($event, 'generation')" />
            <button class="drop-zone" type="button" :disabled="uploadBusy || !canUploadAssets" @click="imageFilePicker?.click()" @dragover.prevent @drop="dropFiles($event, 'generation')">
              <span class="upload-glyph"><Upload :size="20" /></span><span><strong>{{ uploadBusy ? '正在上传…' : '点击添加或把文件拖到这里' }}</strong><small>图片、视频或音频都可以添加 · 不会弹出页面内的上传窗口</small></span><ArrowDownToLine :size="18" class="drop-arrow" />
            </button>
            <div v-if="generationAssets.length" class="asset-list"><AssetTile v-for="asset in generationAssets" :key="asset.id" :asset="asset" :ark-assets-configured="health?.ark_asset_library_configured ?? false" @remove="removeAsset(asset.id)" @retry-ark-asset="retryArkAsset(asset.id)" /></div>
            <p v-if="!canUploadAssets" class="inline-warning"><AlertCircle :size="14" />上传素材前，请先在项目根目录 .env 配好方舟素材 AK/SK 和私有 TOS，然后重启服务。</p>
            <p class="inline-help"><ShieldCheck :size="14" />图片、视频和音频会自动入库并由方舟预处理；生视频时只使用 Active 状态的 asset ID。请确保你有权使用上传素材。</p>
            <p v-if="isVideoTab && generationAssets.some((asset) => asset.ark_asset_status !== 'active')" class="inline-warning"><AlertCircle :size="14" />部分素材仍未处理完成，等它们显示“可用于视频”后再提交。</p>
            <PromptComposer v-model="generationPrompt" :assets="generationAssets" :rows="7" :title="isVideoTab ? '描述这段视频' : '描述要生成的图片'" :hint="isVideoTab ? '写清楚人物或产品做什么、镜头怎么动、发生在什么场景。用 @ 插入具体参考文件。' : '用平常的话描述主体、环境、光线、风格和画面用途。用 @ 插入具体参考图。'" :placeholder="isVideoTab ? '例如：一个年轻人沿海边慢跑，镜头从侧后方平稳跟拍，清晨逆光，海浪在远处，动作自然连续……' : '例如：一瓶青柠气泡水放在阳光照亮的户外木桌上，水珠清晰，清爽夏日色彩，竖版社媒商品图……'" />
            <div class="params-section">
              <div class="params-heading"><div><Settings2 :size="16" /><strong>输出设置</strong></div><span>不确定时先用推荐值</span></div>
              <div v-if="!isVideoTab" class="param-grid image-param-grid">
                <label class="param-control"><span>画面比例</span><select v-model="imageParams.aspect_ratio"><option>1:1</option><option>16:9</option><option>9:16</option><option>4:3</option><option>3:4</option><option>3:2</option><option>2:3</option></select></label>
                <label class="param-control"><span>清晰度</span><select v-model="imageParams.resolution"><option>1K</option><option>1.5K</option><option>2K</option></select></label>
                <label class="param-control"><span>生成数量</span><select v-model.number="imageParams.count"><option :value="1">1 张</option><option :value="2">2 张</option><option :value="3">3 张</option><option :value="4">4 张</option></select></label>
                <label class="param-control style-param"><span>跟随参考风格 <b>{{ imageParams.style_strength }}%</b></span><input v-model.number="imageParams.style_strength" type="range" min="0" max="100" step="5" /></label>
              </div>
              <div v-else class="param-grid video-param-grid">
                <label class="param-control"><span>画面比例</span><select v-model="videoParams.aspect_ratio"><option>16:9</option><option>9:16</option><option>1:1</option><option>4:3</option><option>3:4</option></select></label>
                <label class="param-control"><span>画面清晰度 <small v-if="activeTab === 'video-sample'">Draft 固定 480p</small></span><select :value="activeTab === 'video-sample' ? '480p' : videoParams.resolution" :disabled="activeTab === 'video-sample'" @change="setVideoResolution"><option>480p</option><option>720p</option><option>1080p</option></select></label>
                <label class="param-control"><span>视频时长</span><select v-model.number="videoParams.duration"><option :value="5">5 秒</option><option :value="10">10 秒</option><option :value="15">15 秒</option></select></label>
                <label class="param-control"><span>添加水印</span><select v-model="videoParams.watermark"><option :value="false">不添加</option><option :value="true">添加</option></select></label>
              </div>
              <div class="cost-note"><span class="cost-icon"><Clock3 :size="15" /></span><span>{{ isVideoTab ? '视频生成会产生模型费用。先用短时样片确认方向，满意后再做正片。' : '每张图会产生模型费用。先生成少量结果确认方向，满意后再增加数量。' }}</span><ChevronDown :size="14" /></div>
            </div>
            <div class="generation-footer"><span><ShieldCheck :size="15" />模型结果要先人工检查</span><button class="primary-button generate-button" type="button" :disabled="generationBusy || !canCallArk" @click="submitGeneration"><LoaderCircle v-if="generationBusy" class="spin" :size="17" /><Sparkles v-else :size="17" />{{ generationBusy ? '正在提交…' : isVideoTab ? '开始生成视频' : '生成图片' }}</button></div>
          </section>

          <aside class="result-column">
            <div class="result-heading"><div><div class="kicker">YOUR OUTPUTS</div><h2>生成结果 <span>{{ visibleJobs.length }}</span></h2></div><button class="icon-button" type="button" title="刷新记录" @click="loadJobs"><LoaderCircle v-if="loading" class="spin" :size="17" /><ArrowDownToLine v-else :size="17" /></button></div>
            <div v-if="!visibleJobs.length" class="empty-results"><div class="empty-art"><ImageIcon v-if="!isVideoTab" :size="25" /><Film v-else :size="25" /><span></span><i></i></div><strong>你的作品会出现在这里</strong><p>先写下需求并生成。完成后逐条检查，合格的结果会自动加入优秀 case。</p><div class="empty-meta"><span><Check :size="13" />人工审核</span><span><Heart :size="13" />优秀 case 自动归档</span></div></div>
            <article v-for="job in visibleJobs" :key="job.id" class="job-card">
              <div class="job-card-head"><span class="job-state" :class="`state-${job.status}`"><LoaderCircle v-if="job.status === 'queued' || job.status === 'running'" class="spin" :size="13" /><Check v-else-if="job.status === 'succeeded'" :size="13" /><AlertCircle v-else :size="13" />{{ statusLabel(job.status) }}</span><time>{{ formatDate(job.created_at) }}</time></div>
              <div class="job-prompt">{{ promptPreview(job.display_prompt) }}</div>
              <div v-if="job.status === 'running' || job.status === 'queued'" class="processing-card"><LoaderCircle class="spin" :size="18" /><div><strong>{{ job.kind === 'video' ? '模型正在制作视频' : '模型正在绘制画面' }}</strong><span>稍等一会儿，这个页面会自动更新。</span></div></div>
              <div v-if="job.status === 'failed'" class="job-error"><AlertCircle :size="16" /><span>{{ job.error_message || '本次没有生成成功。调整描述后可以再试。' }}</span></div>
              <div v-for="output in job.outputs" :key="output.id" class="output-item">
                <div class="media-frame" :class="{ 'video-frame': output.media_type === 'video' }">
                  <img v-if="output.media_type === 'image'" :src="mediaSrc(output.media_url)" :alt="`生成图片 ${output.index}`" />
                  <video v-else :src="mediaSrc(output.media_url)" controls playsinline preload="metadata"></video>
                  <span class="output-number">{{ String(output.index).padStart(2, '0') }}</span>
                </div>
                <div class="output-meta"><span class="review-pill" :class="`review-${output.review_status}`">{{ output.review_status === 'pending' ? '待人工审核' : output.review_status === 'qualified' ? '合格 · 已入优秀 case' : '不合格 · 已入 Badcase' }}</span><span v-if="output.request_id" class="request-id">ID {{ output.request_id }}</span></div>
                <div v-if="output.review_status === 'pending'" class="review-actions">
                  <textarea v-model="reviewNotes[output.id]" rows="1" :placeholder="output.media_type === 'video' ? '哪里不合适？（可选，帮助之后复盘）' : '哪里不合适？（可选）'"></textarea>
                  <button class="review-bad" type="button" @click="reviewOutput(output, 'unqualified')"><X :size="14" />不合格</button>
                  <button class="review-good" type="button" @click="reviewOutput(output, 'qualified')"><Check :size="14" />合格</button>
                </div>
                <details class="prompt-details"><summary>查看本次提示词与参数 <ChevronDown :size="14" /></summary><div class="detail-block"><small>模型实际提示词</small><pre>{{ output.model_prompt }}</pre><small>生成参数</small><pre>{{ JSON.stringify(output.parameters, null, 2) }}</pre><small>request ID</small><code>{{ output.request_id || '未返回' }}</code></div></details>
              </div>
              <div v-if="job.status === 'succeeded' && !job.outputs.length" class="job-error"><AlertCircle :size="16" />任务完成但没有可展示的输出，请用 request ID 查阅原始响应。</div>
              <div class="job-foot"><span><Clock3 :size="13" />耗时 {{ formatDuration(job.elapsed_ms) }}</span><span>{{ job.provider_model }}</span><button v-if="job.request_id" type="button" @click="copyText(job.request_id)"><Copy :size="13" />复制 ID</button></div>
            </article>
          </aside>
        </div>
      </template>

      <template v-else-if="activeTab === 'optimization'">
        <section class="panel optimize-panel">
          <div class="panel-title-row"><div><div class="kicker">FIND & IMPROVE</div><h2>找到那次生成，再修正问题</h2><p class="muted-copy">输入结果卡片上的 request ID。原始参数只读，方便你核对这次调用到底用了什么。</p></div><span class="readonly-badge"><ShieldCheck :size="15" />参数只读</span></div>
          <form class="search-row" @submit.prevent="searchRequest"><label for="request-id">Request ID</label><div class="search-input-wrap"><Search :size="17" /><input id="request-id" v-model="requestIdInput" autocomplete="off" placeholder="粘贴结果卡片上的 request ID" /></div><button class="primary-button" type="submit" :disabled="lookupBusy"><LoaderCircle v-if="lookupBusy" class="spin" :size="16" /><Search v-else :size="16" />{{ lookupBusy ? '查找中…' : '查找记录' }}</button></form>
          <div v-if="lookupResult" class="lookup-results">
            <div class="lookup-title"><div><span class="kicker">REQUEST TRACE</span><h3>查到 {{ lookupResult.jobs.length }} 个任务 · {{ lookupResult.calls.length }} 次上游调用</h3></div><span class="trace-id">{{ requestIdInput }}</span></div>
            <div class="lookup-grid">
              <section class="lookup-card"><h4><MessageSquareText :size="15" />原始提示词</h4><pre>{{ lookupResult.jobs[0]?.display_prompt || lookupResult.outputs[0]?.display_prompt || '—' }}</pre><small>模型实际提示词</small><pre>{{ lookupResult.jobs[0]?.model_prompt || lookupResult.outputs[0]?.model_prompt || '—' }}</pre></section>
              <section class="lookup-card"><h4><Settings2 :size="15" />参数信息 <span class="readonly-badge small-readonly">只读</span></h4><pre>{{ JSON.stringify(lookupResult.jobs[0]?.parameters || lookupResult.outputs[0]?.parameters || {}, null, 2) }}</pre><small>模型 · {{ lookupResult.jobs[0]?.provider_model || '—' }}</small><small>任务 ID · {{ lookupResult.jobs[0]?.task_id || lookupResult.outputs[0]?.task_id || '—' }}</small></section>
            </div>
            <div v-for="call in lookupResult.calls" :key="call.id" class="call-row"><span :class="call.response_status && call.response_status < 400 ? 'call-ok' : 'call-failed'">{{ call.response_status || 'ERR' }}</span><strong>{{ call.method }} {{ call.endpoint }}</strong><span>{{ call.request_id || '无 request ID' }}</span><small>{{ formatDuration(call.elapsed_ms) }}</small><details><summary>响应头与原始响应</summary><pre>{{ JSON.stringify(call.response_headers, null, 2) }}\n\n{{ call.response_text }}</pre></details></div>
          </div>
          <div v-if="lookupResult" class="optimization-editor"><PromptComposer v-model="optimizeDirection" :assets="noAssets" :rows="3" title="哪里需要改？" hint="比如：产品包装被改了，人物手指数量异常，镜头运动太急，或者背景颜色偏暖。" placeholder="具体说一下你看到的问题，越清楚越容易对症调整。" /><button class="primary-button optimize-submit" type="button" :disabled="optimizeBusy || !canCallArk" @click="optimize"><LoaderCircle v-if="optimizeBusy" class="spin" :size="16" /><WandSparkles v-else :size="16" />{{ optimizeBusy ? '正在调整…' : '生成优化提示词' }}</button></div>
          <section v-if="optimizedJob" class="optimized-output"><div class="answer-heading"><span class="answer-avatar"><WandSparkles :size="17" /></span><div><div class="kicker">REVISED PROMPT</div><h3>优化后的建议</h3></div></div><pre class="answer-content">{{ optimizedJob.result_text }}</pre><div class="answer-actions"><span class="request-ref">新请求 ID · {{ optimizedJob.request_id || '已记录' }}</span><button class="secondary-button" type="button" @click="copyText(optimizedJob.result_text)"><Copy :size="15" />复制结果</button></div></section>
        </section>
      </template>

      <template v-else-if="activeTab === 'excellent' || activeTab === 'badcase'">
        <div class="library-intro" :class="activeTab === 'badcase' ? 'bad-library' : 'good-library'"><div class="library-icon"><Heart v-if="activeTab === 'excellent'" :size="20" /><AlertCircle v-else :size="20" /></div><div><h2>{{ activeTab === 'excellent' ? '做得好的，留起来' : '踩过的坑，下次避开' }}</h2><p>{{ activeTab === 'excellent' ? '人工审核合格的结果会自动收入这里。点击一条可以查看提示词、参数和 request ID。' : '人工审核不合格的结果会自动收入这里，问题备注也会一起保留，后续可整理成优化 FAQ。' }}</p></div><div class="library-total"><strong>{{ caseItems.length }}</strong><span>条案例</span></div></div>
        <div v-if="!caseItems.length" class="library-empty"><div class="empty-art"><Heart v-if="activeTab === 'excellent'" :size="24" /><AlertCircle v-else :size="24" /></div><h3>这里还没有案例</h3><p>去生成页检查结果并选择“合格”或“不合格”，案例就会自动出现在这里。</p><button class="secondary-button" type="button" @click="activeTab = 'image'"><ImageIcon :size="15" />去生成结果</button></div>
        <div v-else class="case-layout">
          <section class="case-list-panel">
            <div class="case-list-heading"><strong>全部 {{ caseItems.length }} 条</strong><span>按审核时间排列</span></div>
            <button v-for="item in caseItems" :key="item.id" class="case-row" :class="{ selected: selectedCase?.id === item.id }" type="button" @click="showCase(item)">
              <span class="case-kind" :class="item.media_type === 'video' ? 'kind-video' : 'kind-image'">{{ item.media_type === 'video' ? '视频' : '图片' }}</span>
              <span class="case-prompt"><strong>{{ promptPreview(item.display_prompt) }}</strong><small>{{ item.parameters.aspect_ratio || '比例未记录' }} · {{ item.parameters.resolution || '清晰度未记录' }} · {{ formatDate(item.reviewed_at) }}</small></span>
              <span class="case-id">{{ item.request_id || item.task_id || '—' }}</span><ArrowRight :size="16" />
            </button>
          </section>
          <aside v-if="selectedCase" class="case-detail-panel">
            <div class="case-detail-head"><div><div class="kicker">CASE DETAIL</div><h3>案例详情</h3></div><button class="icon-button" type="button" aria-label="关闭详情" @click="selectedCase = null"><X :size="17" /></button></div>
            <div v-if="selectedCase.media_url" class="case-preview"><img v-if="selectedCase.media_type === 'image'" :src="mediaSrc(selectedCase.media_url)" alt="案例产物" /><video v-else :src="mediaSrc(selectedCase.media_url)" controls playsinline></video></div>
            <div class="detail-field"><small>前端显示提示词</small><pre>{{ selectedCase.display_prompt }}</pre></div>
            <div class="detail-field"><small>模型实际提示词（按素材顺序生成）</small><pre>{{ selectedCase.model_prompt }}</pre></div>
            <div class="detail-field"><small>生成参数</small><pre>{{ JSON.stringify(selectedCase.parameters, null, 2) }}</pre></div>
            <div v-if="selectedCase.review_note" class="detail-field"><small>人工备注</small><p class="review-note-text">{{ selectedCase.review_note }}</p></div>
            <div class="detail-identifiers"><div><small>request ID</small><code>{{ selectedCase.request_id || '未返回' }}</code></div><div><small>task ID</small><code>{{ selectedCase.task_id || '未返回' }}</code></div><div><small>审核时间</small><code>{{ formatDate(selectedCase.reviewed_at) }}</code></div></div>
            <button v-if="selectedCase.request_id" class="secondary-button full-width" type="button" @click="requestIdInput = selectedCase?.request_id || ''; activeTab = 'optimization'; void searchRequest()"><Search :size="15" />用这条记录做效果优化</button>
          </aside>
          <aside v-else class="case-detail-placeholder"><div class="placeholder-mark"><ArrowRight :size="19" /></div><strong>选一条案例看看</strong><p>每条都保留原提示词、实际发送内容、参数和请求编号，便于复盘。</p></aside>
        </div>
      </template>

      <footer class="app-footer"><span>灵感工坊 · 本地项目</span><span>人工审核 · 不合格复盘 · 提示词与调用记录可追溯</span><span>模型生成结果不代表客户验收</span></footer>
    </main>
  </div>
</template>

