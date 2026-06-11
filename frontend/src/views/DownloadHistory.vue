<template>
  <div>
    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 20px;">
      <h2>Downloads</h2>
      <el-button @click="loadDownloads">
        <el-icon style="margin-right: 5px;"><Refresh /></el-icon>
        Refresh
      </el-button>
    </div>

    <el-card shadow="hover">
      <el-table :data="downloads" stripe style="width: 100%">
        <el-table-column label="Thumbnail" width="120">
          <template #default="{ row }">
            <el-image
              v-if="row.thumbnail"
              :src="row.thumbnail"
              style="width: 100px; height: 60px; border-radius: 4px;"
              fit="cover"
            />
            <div v-else class="thumb-placeholder">
              No image
            </div>
          </template>
        </el-table-column>
        <el-table-column prop="title" label="Title" min-width="250" show-overflow-tooltip />
        <el-table-column prop="video_id" label="Video ID" width="140" />
        <el-table-column prop="quality" label="Quality" width="80" />
        <el-table-column prop="status" label="Status" width="100">
          <template #default="{ row }">
            <el-tag :type="row.status === 'completed' ? 'success' : 'danger'" size="small">
              {{ row.status }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="downloaded_at" label="Downloaded At" width="180" />
        <el-table-column label="Actions" width="100" fixed="right">
          <template #default="{ row }">
            <el-button size="small" type="danger" @click="handleDelete(row)">Delete</el-button>
          </template>
        </el-table-column>
      </el-table>

      <div style="display: flex; justify-content: flex-end; margin-top: 20px;">
        <el-pagination
          v-model:current-page="page"
          :page-size="20"
          :total="total"
          layout="total, prev, pager, next"
          @current-change="loadDownloads"
        />
      </div>
    </el-card>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'
import { deleteDownload, getDownloads } from '../api.js'

const downloads = ref([])
const total = ref(0)
const page = ref(1)

const loadDownloads = async () => {
  try {
    const res = await getDownloads({ page: page.value, size: 20 })
    downloads.value = res.data.data.list || []
    total.value = res.data.data.total || 0
  } catch (e) {
    ElMessage.error('Failed to load downloads')
  }
}

const handleDelete = async (row) => {
  try {
    await ElMessageBox.confirm('Delete this download record and local file?', 'Confirm', { type: 'warning' })
    await deleteDownload(row.id)
    ElMessage.success('Deleted')
    await loadDownloads()
  } catch (e) {
    // ignore cancel
  }
}

onMounted(loadDownloads)
</script>

<style scoped>
.thumb-placeholder {
  width: 100px;
  height: 60px;
  background: #f0f0f0;
  border-radius: 4px;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #999;
  font-size: 12px;
}
</style>
