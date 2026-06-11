<template>
  <div>
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px; gap: 12px; flex-wrap: wrap;">
      <h2>Tasks</h2>
      <div style="display: flex; gap: 8px; flex-wrap: wrap;">
        <el-button @click="goPicker">Open Picker</el-button>
        <el-button type="primary" @click="showAddDialog = true">
          <el-icon style="margin-right: 5px;"><Plus /></el-icon>
          New Task
        </el-button>
      </div>
    </div>

    <el-card shadow="hover">
      <el-table :data="tasks" stripe style="width: 100%">
        <el-table-column prop="id" label="ID" width="60" />
        <el-table-column prop="name" label="Task Name" min-width="180">
          <template #default="{ row }">
            {{ row.name || 'Untitled task' }}
            <div v-if="row.source_title" style="font-size: 12px; color: #999; margin-top: 4px;">
              Source: {{ row.source_title }}
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="url" label="URL" min-width="240" show-overflow-tooltip />
        <el-table-column label="Mode" width="90">
          <template #default="{ row }">
            <el-tag :type="row.schedule_type === 'cron' ? 'warning' : 'info'" size="small">
              {{ row.schedule_type === 'cron' ? 'Cron' : 'Once' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="quality" label="Quality" width="90" />
        <el-table-column label="Status" width="110">
          <template #default="{ row }">
            <el-tag :type="statusTagType(row.status)" size="small">
              {{ statusLabel(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="Progress" min-width="260">
          <template #default="{ row }">
            <el-progress
              :percentage="normalizeProgress(row.progress_percent)"
              :status="row.status === 'failed' ? 'exception' : undefined"
              :stroke-width="14"
              :text-inside="true"
            />
            <div style="font-size: 12px; color: #666; margin-top: 6px;">
              {{ progressText(row) }}
            </div>
            <div v-if="row.current_video" style="font-size: 12px; color: #999; margin-top: 4px;" :title="row.current_video">
              Current: {{ row.current_video }}
            </div>
            <div v-if="row.status === 'failed' && row.last_error" style="font-size: 12px; color: #e67e22; margin-top: 4px;" :title="row.last_error">
              Error: {{ row.last_error }}
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="created_at" label="Created At" width="170" />
        <el-table-column label="Actions" width="430" fixed="right">
          <template #default="{ row }">
            <el-button size="small" type="primary" :disabled="row.status === 'running'" @click="handleRun(row)">Run</el-button>
            <el-button size="small" @click="handleShowDetail(row)">Details</el-button>
            <el-button
              size="small"
              type="warning"
              :disabled="row.status === 'running' || !Number(row.failed_videos || 0)"
              @click="handleRetryFailed(row)"
            >
              Retry Failed
            </el-button>
            <el-button v-if="row.source_url" size="small" @click="goSource(row)">Open Source</el-button>
            <el-button size="small" :type="row.enabled ? 'warning' : 'success'" @click="handleToggle(row)">
              {{ row.enabled ? 'Disable' : 'Enable' }}
            </el-button>
            <el-button size="small" type="danger" @click="handleDelete(row)">Delete</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="showAddDialog" title="Create Download Task" width="600px">
      <el-form :model="form" label-width="100px">
        <el-form-item label="Task Name">
          <el-input v-model="form.name" placeholder="Optional, defaults to the video title" />
        </el-form-item>
        <el-form-item label="MGTV URL" required>
          <el-input v-model="form.url" placeholder="https://www.mgtv.com/b/xxxxx/yyyyy.html 或直接输入视频ID" />
          <div style="font-size: 12px; color: #999; margin-top: 5px;">
            支持单集链接、专辑链接、视频数字ID、手机版链接等。
          </div>
        </el-form-item>
        <el-form-item label="Quality">
          <el-select v-model="form.quality" style="width: 150px;">
            <el-option label="1080P (蓝光)" value="1080" />
            <el-option label="720P (超清)" value="720" />
            <el-option label="480P (高清)" value="480" />
            <el-option label="AUTO" value="AUTO" />
          </el-select>
        </el-form-item>
        <el-form-item label="Schedule">
          <el-radio-group v-model="form.schedule_type">
            <el-radio label="once">Run once</el-radio>
            <el-radio label="cron">Cron</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item v-if="form.schedule_type === 'cron'" label="Cron Expr">
          <el-input v-model="form.cron_expr" placeholder="min hour day month weekday" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showAddDialog = false">Cancel</el-button>
        <el-button type="primary" @click="handleCreate">Create</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="showDetailDialog" :title="detailTitle" width="960px" destroy-on-close>
      <div v-loading="detailLoading">
        <el-descriptions :column="4" border size="small">
          <el-descriptions-item label="Total">{{ detailSummary.total_videos }}</el-descriptions-item>
          <el-descriptions-item label="Processed">{{ detailSummary.processed_videos }}</el-descriptions-item>
          <el-descriptions-item label="Success">{{ detailSummary.completed_videos }}</el-descriptions-item>
          <el-descriptions-item label="Failed">{{ detailSummary.failed_videos }}</el-descriptions-item>
        </el-descriptions>

        <div style="margin-top: 14px; margin-bottom: 8px; font-weight: 600;">Failed Episodes</div>
        <el-table :data="failedItems" size="small" max-height="260">
          <el-table-column prop="title" label="Episode" min-width="220" />
          <el-table-column prop="attempts" label="Attempts" width="90" />
          <el-table-column prop="quality_used" label="Final Quality" width="110">
            <template #default="{ row }">
              {{ row.quality_used || '-' }}
            </template>
          </el-table-column>
          <el-table-column prop="error_msg" label="Reason" min-width="300" show-overflow-tooltip />
        </el-table>

        <div style="margin-top: 14px; margin-bottom: 8px; font-weight: 600;">Episode Details</div>
        <el-table :data="detailItems" size="small" max-height="300">
          <el-table-column prop="item_order" label="#" width="60">
            <template #default="{ row }">
              {{ Number(row.item_order || 0) + 1 }}
            </template>
          </el-table-column>
          <el-table-column prop="title" label="Episode" min-width="220" />
          <el-table-column label="Status" width="100">
            <template #default="{ row }">
              <el-tag :type="itemStatusType(row.status)" size="small">{{ itemStatusLabel(row.status) }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="attempts" label="Attempts" width="90" />
          <el-table-column prop="quality_used" label="Quality" width="90">
            <template #default="{ row }">
              {{ row.quality_used || '-' }}
            </template>
          </el-table-column>
          <el-table-column prop="error_msg" label="Error" min-width="260" show-overflow-tooltip />
        </el-table>
      </div>
      <template #footer>
        <el-button @click="showDetailDialog = false">Close</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus } from '@element-plus/icons-vue'
import {
  createTask,
  deleteTask,
  getTaskDetail,
  getTasks,
  retryFailedTask,
  runTask,
  updateTask,
} from '../api.js'

const router = useRouter()
const tasks = ref([])
const showAddDialog = ref(false)
const pollTimer = ref(null)
const showDetailDialog = ref(false)
const detailLoading = ref(false)
const detailTitle = ref('Task Details')
const detailItems = ref([])
const failedItems = ref([])
const detailSummary = ref({
  total_videos: 0,
  processed_videos: 0,
  completed_videos: 0,
  failed_videos: 0,
  skipped_videos: 0,
})
const form = ref({
  name: '',
  url: '',
  quality: '1080',
  schedule_type: 'once',
  cron_expr: '0 9 * * *',
})

const statusLabel = (status) => {
  if (status === 'running') return 'Running'
  if (status === 'completed') return 'Completed'
  if (status === 'failed') return 'Failed'
  return 'Pending'
}

const statusTagType = (status) => {
  if (status === 'running') return 'warning'
  if (status === 'completed') return 'success'
  if (status === 'failed') return 'danger'
  return 'info'
}

const itemStatusLabel = (status) => {
  if (status === 'completed') return 'Success'
  if (status === 'failed') return 'Failed'
  if (status === 'skipped') return 'Skipped'
  if (status === 'running') return 'Running'
  return 'Pending'
}

const itemStatusType = (status) => {
  if (status === 'completed') return 'success'
  if (status === 'failed') return 'danger'
  if (status === 'skipped') return 'info'
  if (status === 'running') return 'warning'
  return 'info'
}

const normalizeProgress = (value) => {
  const number = Number(value || 0)
  return Math.max(0, Math.min(100, Math.round(number)))
}

const progressText = (row) => {
  if (row.status === 'failed' && row.last_error) return 'Failed. See the error text.'
  if (row.progress_text) return row.progress_text
  if (row.completed_videos || row.total_videos) return `${row.completed_videos || 0}/${row.total_videos || 0}`
  if (row.status === 'completed') return 'Completed'
  if (row.status === 'running') return 'Running...'
  return 'Waiting to run'
}

const loadTasks = async () => {
  try {
    const res = await getTasks()
    tasks.value = res.data.data || []
  } catch (e) {
    ElMessage.error('Failed to load tasks')
  }
}

const loadTaskDetail = async (taskId) => {
  detailLoading.value = true
  try {
    const res = await getTaskDetail(taskId)
    const payload = res.data?.data || {}
    const task = payload.task || {}
    detailTitle.value = `Task Details - ${task.name || `#${taskId}`}`
    detailItems.value = payload.items || []
    failedItems.value = payload.failed_items || []
    detailSummary.value = payload.summary || {
      total_videos: 0,
      processed_videos: 0,
      completed_videos: 0,
      failed_videos: 0,
      skipped_videos: 0,
    }
  } catch (e) {
    ElMessage.error('Failed to load task details')
  } finally {
    detailLoading.value = false
  }
}

const startPolling = () => {
  if (pollTimer.value) return
  pollTimer.value = setInterval(loadTasks, 3000)
}

const stopPolling = () => {
  if (!pollTimer.value) return
  clearInterval(pollTimer.value)
  pollTimer.value = null
}

const handleCreate = async () => {
  if (!form.value.url) {
    ElMessage.warning('Please enter a MGTV URL')
    return
  }
  try {
    await createTask(form.value)
    ElMessage.success('Task created')
    showAddDialog.value = false
    form.value = { name: '', url: '', quality: '1080', schedule_type: 'once', cron_expr: '0 9 * * *' }
    await loadTasks()
  } catch (e) {
    ElMessage.error('Create failed: ' + (e.response?.data?.detail || e.message))
  }
}

const handleRun = async (row) => {
  try {
    await runTask(row.id)
    ElMessage.success('Task started')
    await loadTasks()
  } catch (e) {
    ElMessage.error('Run failed: ' + (e.response?.data?.detail || e.message))
  }
}

const handleShowDetail = async (row) => {
  showDetailDialog.value = true
  await loadTaskDetail(row.id)
}

const handleRetryFailed = async (row) => {
  try {
    await retryFailedTask(row.id)
    ElMessage.success('Retry started for failed episodes')
    await loadTasks()
    if (showDetailDialog.value) {
      await loadTaskDetail(row.id)
    }
  } catch (e) {
    ElMessage.error('Retry failed: ' + (e.response?.data?.detail || e.message))
  }
}

const handleToggle = async (row) => {
  try {
    await updateTask(row.id, { enabled: !row.enabled })
    ElMessage.success(row.enabled ? 'Task disabled' : 'Task enabled')
    await loadTasks()
  } catch (e) {
    ElMessage.error('Update failed')
  }
}

const handleDelete = async (row) => {
  try {
    await ElMessageBox.confirm('Delete this task?', 'Confirm', { type: 'warning' })
    await deleteTask(row.id)
    ElMessage.success('Task deleted')
    await loadTasks()
  } catch (e) {
    // ignore cancel
  }
}

const goPicker = () => router.push('/picker')
const goSource = (row) => router.push({ path: '/picker', query: { source: row.source_url } })

onMounted(async () => {
  await loadTasks()
  startPolling()
})

onUnmounted(() => {
  stopPolling()
})
</script>
