<template>
  <div>
    <div class="page-head">
      <div>
        <h2>Picker Workspace</h2>
        <p class="subtext">搜索芒果TV内容，选择来源页，解析可下载的剧集。</p>
      </div>
      <el-button @click="goTasks">Open Tasks</el-button>
    </div>

    <el-card shadow="hover" style="margin-bottom: 16px;">
      <div class="combo-grid">
        <el-input v-model.trim="filterInputs.global" placeholder="全局关键词（可选）" />
        <el-input v-model.trim="filterInputs.tv" placeholder="电视剧关键词（可选）" />
        <el-input v-model.trim="filterInputs.movie" placeholder="电影关键词（可选）" />
        <el-input v-model.trim="filterInputs.show" placeholder="综艺关键词（可选）" />
        <el-input v-model.trim="filterInputs.cartoon" placeholder="动漫关键词（可选）" />
        <el-input v-model.trim="filterInputs.doc" placeholder="纪录片关键词（可选）" />
      </div>
      <div class="toolbar">
        <el-input v-model.trim="searchQuery" placeholder="主搜索词 / 视频ID / 芒果TV链接" clearable @keyup.enter="handleSearch" />
        <el-select v-model="quality" style="width: 140px;">
          <el-option label="1080P (蓝光)" value="1080" />
          <el-option label="720P (超清)" value="720" />
          <el-option label="480P (高清)" value="480" />
          <el-option label="AUTO" value="AUTO" />
        </el-select>
        <el-button @click="clearAllFilters">全部清空</el-button>
        <el-button type="primary" :loading="searching" @click="handleSearch">Search</el-button>
      </div>
      <div class="hint-row">
        <span>VIP下载需要在设置页面上传 cookies.txt。解析和下载共用同一个Cookie文件。</span>
        <el-button link type="primary" @click="goSettings">打开设置</el-button>
      </div>
    </el-card>

    <el-card v-if="candidates.length > 0" shadow="hover" style="margin-bottom: 16px;">
      <template #header>
        <div class="panel-head">
          <span>Step 1: 候选列表</span>
          <span class="subtext">{{ candidates.length }} 条结果</span>
        </div>
      </template>
      <div class="subtext status-line">{{ searchStatusText }}</div>
      <el-table :data="candidates" stripe max-height="320">
        <el-table-column prop="title" label="Title" min-width="280" show-overflow-tooltip />
        <el-table-column label="Type" width="100">
          <template #default="{ row }">{{ sourceTypeLabel(row.source_type) }}</template>
        </el-table-column>
        <el-table-column label="Video ID" width="140" show-overflow-tooltip>
          <template #default="{ row }">{{ row.vid || row.id }}</template>
        </el-table-column>
        <el-table-column label="Action" width="130" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" :loading="resolving && selectedCandidate?.url === row.url" @click="handleResolveCandidate(row)">
              Select & Resolve
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <div v-if="resolved" class="workspace-grid">
      <el-card shadow="hover" class="player-panel">
        <template #header>
          <div class="panel-head">
            <span>Step 2: 剧集预览</span>
            <span class="subtext">{{ currentPreviewTitle }}</span>
          </div>
        </template>
        <iframe v-if="previewUrl" :src="previewUrl" frameborder="0" allowfullscreen class="player-frame" />
        <el-empty v-else description="该内容暂无嵌入式播放器预览，但仍可加入下载队列。" />
        <div class="source-summary">
          <el-image v-if="resolved.thumbnail" :src="resolved.thumbnail" fit="cover" class="cover" />
          <div class="source-text">
            <div class="source-title">{{ resolved.title }}</div>
            <div class="subtext">{{ sourceTypeLabel(resolved.source_type) }} · {{ filteredItems.length }} 集</div>
          </div>
        </div>
      </el-card>

      <el-card shadow="hover" class="list-panel">
        <template #header>
          <div class="panel-head">
            <span>剧集列表</span>
            <span class="subtext">已选 {{ selectedRows.length }} / {{ filteredItems.length }}</span>
          </div>
        </template>
        <div class="list-toolbar">
          <el-input v-model.trim="keyword" placeholder="按标题过滤" clearable />
          <el-button @click="selectAllVisible">全选</el-button>
          <el-button @click="invertSelection">反选</el-button>
          <el-button type="primary" :disabled="selectedRows.length === 0" :loading="creating" @click="openCreateBatchDialog">
            创建批量任务
          </el-button>
        </div>
        <el-table ref="tableRef" :data="filteredItems" stripe height="560" @selection-change="handleSelectionChange" @row-click="handlePreview">
          <el-table-column type="selection" width="50" />
          <el-table-column label="#" width="60">
            <template #default="{ row }">{{ row.order + 1 }}</template>
          </el-table-column>
          <el-table-column prop="title" label="Title" min-width="220" show-overflow-tooltip />
          <el-table-column label="Duration" width="100">
            <template #default="{ row }">{{ formatDuration(row.duration) }}</template>
          </el-table-column>
          <el-table-column label="Action" width="100" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" @click.stop="handlePreview(row)">Preview</el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-card>
    </div>

    <el-empty v-else description="搜索关键词/视频ID/芒果TV链接，选择一个结果进行解析，即可选择剧集。" />

    <el-dialog v-model="showCreateDialog" title="创建批量下载任务" width="520px">
      <el-form label-width="100px">
        <el-form-item label="任务名称">
          <el-input v-model.trim="batchTaskName" placeholder="输入简短的任务名称" maxlength="80" show-word-limit />
        </el-form-item>
        <el-form-item>
          <span class="subtext">该名称将作为任务标题和下载文件夹名称。</span>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showCreateDialog = false">取消</el-button>
        <el-button type="primary" :loading="creating" @click="handleCreateBatch">创建</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { createBatchTask, resolvePicker, searchPicker } from '../api.js'

const route = useRoute()
const router = useRouter()
const tableRef = ref(null)
const searchQuery = ref('')
const quality = ref('1080')
const searching = ref(false)
const resolving = ref(false)
const creating = ref(false)
const candidates = ref([])
const searchStatusText = ref('')
const selectedCandidate = ref(null)
const resolved = ref(null)
const selectedRows = ref([])
const previewItem = ref(null)
const keyword = ref('')
const showCreateDialog = ref(false)
const batchTaskName = ref('')
const filterInputs = ref({
  global: '',
  tv: '',
  movie: '',
  show: '',
  cartoon: '',
  doc: '',
})
const FILTERS_STORAGE_KEY = 'mgtv_picker_search_filters_v1'

const filteredItems = computed(() => {
  const items = resolved.value?.items || []
  const text = keyword.value.trim().toLowerCase()
  if (!text) return items
  return items.filter((item) => item.title.toLowerCase().includes(text))
})

const currentPreviewTitle = computed(() => previewItem.value?.title || '未选择预览项')

const previewUrl = computed(() => {
  const url = previewItem.value?.url || ''
  const vidMatch = url.match(/mgtv\.com\/b\/\d+\/(\d+)\.html/)
  const vid = vidMatch ? vidMatch[1] : (previewItem.value?.id || '')
  if (vid) return `https://player.mgtv.com/player.html?video_id=${vid}`
  return ''
})

watch(filteredItems, async () => {
  await nextTick()
  restoreSelection()
})

const clearResolvedState = async () => {
  resolved.value = null
  previewItem.value = null
  selectedRows.value = []
  keyword.value = ''
  await nextTick()
  tableRef.value?.clearSelection()
}

const persistFilters = () => {
  const payload = {
    searchQuery: searchQuery.value || '',
    quality: quality.value || '1080',
    filters: { ...filterInputs.value },
  }
  localStorage.setItem(FILTERS_STORAGE_KEY, JSON.stringify(payload))
}

const restoreFilters = () => {
  try {
    const raw = localStorage.getItem(FILTERS_STORAGE_KEY)
    if (!raw) return
    const data = JSON.parse(raw)
    searchQuery.value = String(data.searchQuery || '')
    quality.value = String(data.quality || '1080')
    const f = data.filters || {}
    filterInputs.value.global = String(f.global || '')
    filterInputs.value.tv = String(f.tv || '')
    filterInputs.value.movie = String(f.movie || '')
    filterInputs.value.show = String(f.show || '')
    filterInputs.value.cartoon = String(f.cartoon || '')
    filterInputs.value.doc = String(f.doc || '')
  } catch (e) {
    // ignore broken cache
  }
}

const restoreSelection = () => {
  const table = tableRef.value
  if (!table) return
  const selectedKeys = new Set(selectedRows.value.map((item) => item.url))
  filteredItems.value.forEach((item) => {
    table.toggleRowSelection(item, selectedKeys.has(item.url))
  })
}

const resolveFromUrl = async (url) => {
  resolving.value = true
  try {
    const res = await resolvePicker(url)
    resolved.value = res.data.data
    previewItem.value = resolved.value.items[0] || null
    selectedRows.value = []
    keyword.value = ''
    await nextTick()
    tableRef.value?.clearSelection()
  } finally {
    resolving.value = false
  }
}

const handleSearch = async () => {
  if (!searchQuery.value) {
    ElMessage.warning('请输入关键词、视频ID或芒果TV链接。')
    return
  }
  searching.value = true
  try {
    await clearResolvedState()
    selectedCandidate.value = null
    searchStatusText.value = `搜索中: ${searchQuery.value}`
    const activeFilters = {
      global: filterInputs.value.global,
      tv: filterInputs.value.tv,
      movie: filterInputs.value.movie,
      show: filterInputs.value.show,
      cartoon: filterInputs.value.cartoon,
      doc: filterInputs.value.doc,
    }
    const res = await searchPicker(searchQuery.value, 20, 'global', activeFilters)
    candidates.value = res.data.data.items || []
    if (!candidates.value.length) {
      searchStatusText.value = `无搜索结果: ${searchQuery.value}`
      ElMessage.info('未找到候选内容，可尝试更换关键词或直接粘贴芒果TV链接。')
    } else {
      searchStatusText.value = `找到 ${candidates.value.length} 条候选`
    }
  } catch (error) {
    const status = error?.response?.status
    const detail = error?.response?.data?.detail || error.message || '搜索失败'
    if (status === 404) {
      searchStatusText.value = '搜索接口不可用 (404)'
      ElMessage.error('搜索接口不可用，请检查后端是否已启动。')
    } else if (status >= 500 || status === 0 || !status) {
      searchStatusText.value = `搜索服务异常 (${status || 'network'})`
      ElMessage.error('搜索服务异常，请稍后重试。')
    } else {
      searchStatusText.value = `搜索请求失败 (${status}): ${detail}`
      ElMessage.error(detail)
    }
  } finally {
    searching.value = false
  }
}

const clearAllFilters = () => {
  searchQuery.value = ''
  filterInputs.value = { global: '', tv: '', movie: '', show: '', cartoon: '', doc: '' }
  searchStatusText.value = ''
  candidates.value = []
  persistFilters()
}

const handleResolveCandidate = async (row) => {
  selectedCandidate.value = row
  try {
    await resolveFromUrl(row.url)
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || error.message || '解析失败')
  }
}

const handleSelectionChange = (rows) => {
  selectedRows.value = rows
}

const handlePreview = (row) => {
  previewItem.value = row
}

const selectAllVisible = () => {
  filteredItems.value.forEach((item) => tableRef.value?.toggleRowSelection(item, true))
}

const invertSelection = () => {
  const selected = new Set(selectedRows.value.map((item) => item.url))
  filteredItems.value.forEach((item) => {
    tableRef.value?.toggleRowSelection(item, !selected.has(item.url))
  })
}

const handleCreateBatch = async () => {
  if (!resolved.value || selectedRows.value.length === 0) {
    ElMessage.warning('请先选择至少一集。')
    return
  }
  if (!batchTaskName.value.trim()) {
    ElMessage.warning('请输入任务名称。')
    return
  }
  creating.value = true
  try {
    const sourceUrl = resolved.value.source_url || selectedCandidate.value?.url || searchQuery.value
    const res = await createBatchTask({
      name: batchTaskName.value.trim(),
      quality: quality.value,
      source_type: resolved.value.source_type,
      source_title: resolved.value.title,
      source_url: sourceUrl,
      items: selectedRows.value.map((item) => ({
        id: item.id,
        title: item.title,
        url: item.url,
        duration: item.duration,
        thumbnail: item.thumbnail,
        order: item.order,
      })),
    })
    ElMessage.success(`批量任务已创建，共 ${res.data.data.queued_count} 集。`)
    showCreateDialog.value = false
    router.push('/tasks')
  } catch (error) {
    ElMessage.error(error.response?.data?.detail || error.message || '批量创建失败')
  } finally {
    creating.value = false
  }
}

const openCreateBatchDialog = () => {
  if (!resolved.value) return
  const fallback = (resolved.value.title || 'MGTV Batch Task').trim()
  batchTaskName.value = fallback.slice(0, 40)
  showCreateDialog.value = true
}

const formatDuration = (seconds) => {
  const total = Number(seconds || 0)
  if (!total) return '--:--'
  const h = Math.floor(total / 3600)
  const m = Math.floor((total % 3600) / 60)
  const s = total % 60
  if (h > 0) return `${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
}

const sourceTypeLabel = (type) => {
  if (type === 'tv') return '电视剧'
  if (type === 'movie') return '电影'
  if (type === 'show') return '综艺'
  if (type === 'cartoon') return '动漫'
  if (type === 'doc') return '纪录片'
  if (type === 'album') return '专辑'
  return '视频'
}

const goTasks = () => router.push('/tasks')
const goSettings = () => router.push('/settings')

onMounted(async () => {
  restoreFilters()
  const source = route.query.source
  if (typeof source === 'string' && source) {
    searchQuery.value = source
    selectedCandidate.value = { url: source }
    try {
      await resolveFromUrl(source)
    } catch (error) {
      ElMessage.error(error.response?.data?.detail || error.message || '解析失败')
    }
  }
})

watch(
  [searchQuery, quality, () => filterInputs.value.global, () => filterInputs.value.tv, () => filterInputs.value.movie, () => filterInputs.value.show, () => filterInputs.value.cartoon, () => filterInputs.value.doc],
  () => {
    persistFilters()
  }
)
</script>

<style scoped>
.page-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 16px; gap: 12px; }
.subtext { color: #909399; font-size: 13px; }
.toolbar { display: grid; grid-template-columns: 1fr 140px auto auto; gap: 12px; }
.combo-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 10px; margin-bottom: 10px; }
.hint-row { margin-top: 12px; display: flex; justify-content: space-between; align-items: center; gap: 12px; font-size: 13px; color: #606266; }
.workspace-grid { display: grid; grid-template-columns: minmax(320px, 1fr) minmax(420px, 1.2fr); gap: 16px; }
.player-panel, .list-panel { min-height: 700px; }
.panel-head { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.player-frame { width: 100%; height: 420px; border-radius: 12px; background: #111; }
.source-summary { margin-top: 16px; display: flex; gap: 12px; }
.cover { width: 128px; height: 72px; border-radius: 10px; flex: none; }
.source-title { font-size: 16px; font-weight: 600; margin-bottom: 6px; }
.list-toolbar { display: grid; grid-template-columns: 1fr auto auto auto; gap: 12px; margin-bottom: 12px; }
.status-line { margin-bottom: 8px; }
@media (max-width: 1100px) { .workspace-grid { grid-template-columns: 1fr; } }
@media (max-width: 768px) {
  .toolbar, .list-toolbar, .combo-grid { grid-template-columns: 1fr; }
  .hint-row, .page-head, .panel-head { align-items: flex-start; flex-direction: column; }
  .player-frame { height: 240px; }
}
</style>
