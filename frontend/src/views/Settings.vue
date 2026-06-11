<template>
  <div>
    <h2 style="margin-bottom: 20px;">系统设置</h2>

    <el-card shadow="hover" style="max-width: 680px;">
      <el-form :model="form" label-width="120px">
        <el-form-item label="下载路径">
          <el-input v-model.trim="form.download_path" placeholder="~/Videos/mgtv">
            <template #append>
              <el-button @click="resetDownloadPath">恢复默认</el-button>
            </template>
          </el-input>
          <div style="font-size: 12px; color: #999; margin-top: 5px;">
            留空保存会恢复到系统默认视频目录。
          </div>
        </el-form-item>
        <el-form-item label="默认清晰度">
          <el-select v-model="form.default_quality" style="width: 150px;">
            <el-option label="1080P (蓝光)" value="1080" />
            <el-option label="720P (超清)" value="720" />
            <el-option label="480P (高清)" value="480" />
            <el-option label="AUTO" value="AUTO" />
          </el-select>
        </el-form-item>
        <el-form-item label="最大并发数">
          <el-input-number v-model="form.max_concurrent" :min="1" :max="10" />
        </el-form-item>
      </el-form>

      <div style="text-align: center;">
        <el-button type="primary" @click="handleSave">保存设置</el-button>
      </div>
    </el-card>

    <el-card shadow="hover" style="max-width: 680px; margin-top: 20px;">
      <h3 style="margin-bottom: 15px;">芒果TV登录态</h3>
      <div style="display: flex; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 12px;">
        <el-tag :type="form.cookie_file_exists ? 'success' : 'info'">
          {{ form.cookie_file_exists ? '已上传 cookies.txt' : '未上传 cookies.txt' }}
        </el-tag>
        <span style="color: #666; font-size: 13px;">
          最近更新：{{ form.cookie_updated_at || '暂无' }}
        </span>
      </div>
      <el-upload
        :show-file-list="false"
        :auto-upload="false"
        accept=".txt"
        :on-change="handleCookieSelect"
      >
        <el-button type="primary">选择 cookies.txt</el-button>
      </el-upload>
      <p style="color: #666; line-height: 1.8; margin-top: 12px;">
        通过 cookies.txt 提供VIP登录能力，用于下载会员或付费内容。请先在浏览器登录芒果TV VIP账号，再导出Cookie。
      </p>

      <el-divider />

      <h4 style="margin-bottom: 12px;">专用登录窗口一键同步（推荐）</h4>
      <div style="display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 10px;">
        <el-button type="primary" @click="handleOpenManagedLogin">打开专用登录窗口</el-button>
        <el-button type="success" :loading="syncingManagedCookies" @click="handleSyncManagedCookies">
          一键同步登录态（无需复制）
        </el-button>
      </div>
      <p style="color: #666; line-height: 1.8; margin-top: 8px;">
        建议流程：1) 打开专用登录窗口并在芒果TV完成VIP登录；2) 回到本页点击"一键同步登录态"。
      </p>

    </el-card>
  </div>
</template>

<script setup>
import { ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import {
  getSettings,
  openLoginBrowser,
  syncManagedCookies,
  updateSetting,
  uploadCookies,
} from '../api.js'

const DEFAULT_DOWNLOAD_PATH = '~/Videos/mgtv'

const form = ref({
  download_path: DEFAULT_DOWNLOAD_PATH,
  default_quality: '1080',
  max_concurrent: 3,
  cookie_file_exists: false,
  cookie_updated_at: '',
})
const syncingManagedCookies = ref(false)

const loadSettings = async () => {
  try {
    const res = await getSettings()
    const data = res.data.data || {}
    form.value.download_path = data.download_path || DEFAULT_DOWNLOAD_PATH
    form.value.default_quality = data.default_quality || '1080'
    form.value.max_concurrent = parseInt(data.max_concurrent) || 3
    form.value.cookie_file_exists = Boolean(data.cookie_file_exists)
    form.value.cookie_updated_at = data.cookie_updated_at || ''
  } catch (e) {
    ElMessage.error('加载设置失败')
  }
}

const resetDownloadPath = () => {
  form.value.download_path = DEFAULT_DOWNLOAD_PATH
}

const handleSave = async () => {
  try {
    const downloadPath = form.value.download_path?.trim() || DEFAULT_DOWNLOAD_PATH
    await updateSetting({ key: 'download_path', value: downloadPath })
    await updateSetting({ key: 'default_quality', value: form.value.default_quality })
    await updateSetting({ key: 'max_concurrent', value: String(form.value.max_concurrent) })
    form.value.download_path = downloadPath
    ElMessage.success('设置已保存')
  } catch (e) {
    ElMessage.error('保存失败')
  }
}

const handleCookieSelect = async (uploadFile) => {
  if (!uploadFile?.raw) return
  try {
    const res = await uploadCookies(uploadFile.raw)
    form.value.cookie_file_exists = true
    form.value.cookie_updated_at = res.data.data.updated_at
    ElMessage.success('cookies.txt 上传成功')
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || e.message || '上传失败')
  }
}

const handleOpenManagedLogin = async () => {
  try {
    await openLoginBrowser()
    ElMessage.success('已打开专用登录窗口，请在该窗口完成芒果TV VIP登录')
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || e.message || '打开登录窗口失败')
  }
}

const handleSyncManagedCookies = async () => {
  syncingManagedCookies.value = true
  try {
    const res = await syncManagedCookies()
    form.value.cookie_file_exists = true
    form.value.cookie_updated_at = res.data.data.updated_at
    ElMessage.success(`同步成功，已保存 ${res.data.data.cookie_count} 条 cookie`)
  } catch (e) {
    ElMessage.error(e.response?.data?.detail || e.message || '同步失败')
  } finally {
    syncingManagedCookies.value = false
  }
}

onMounted(loadSettings)
</script>
