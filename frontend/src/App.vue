<template>
  <el-container :style="{ height: '100vh', flexDirection: isMobile ? 'column' : 'row' }">
    <div class="app-header">
      <span class="app-title">芒果TV下载器</span>
    </div>

    <el-aside
      :width="isMobile ? '100%' : '180px'"
      :style="{ background: '#304156', display: isMobile ? 'none' : 'flex', flexDirection: 'column' }"
    >
      <el-menu
        :default-active="activeMenu"
        background-color="#304156"
        text-color="#bfcbd9"
        active-text-color="#409EFF"
        router
        style="border-right: none; flex: 1;"
      >
        <el-menu-item index="/tasks">
          <el-icon><List /></el-icon>
          <span>任务</span>
        </el-menu-item>
        <el-menu-item index="/picker">
          <el-icon><Film /></el-icon>
          <span>选片下载</span>
        </el-menu-item>
        <el-menu-item index="/downloads">
          <el-icon><VideoCamera /></el-icon>
          <span>下载记录</span>
        </el-menu-item>
        <el-menu-item index="/settings">
          <el-icon><Setting /></el-icon>
          <span>设置</span>
        </el-menu-item>
      </el-menu>

      <div style="padding: 12px; border-top: 1px solid #3d4a5a;">
        <el-button
          size="small"
          @click="toggleMobile"
          :style="{ background: isMobile ? '#67C23A' : '#409EFF', border: 'none', color: 'white', width: '100%', fontSize: '13px' }"
        >
          {{ isMobile ? '手机模式' : '桌面模式' }}
        </el-button>
      </div>
    </el-aside>

    <el-main :style="{ background: '#f0f2f5', padding: isMobile ? '12px' : '20px', flex: 1, overflow: 'auto' }">
      <router-view />
    </el-main>

    <div v-if="isMobile" class="mobile-nav">
      <div @click="navigate('/tasks')" :style="mobileItemStyle('/tasks')">
        <el-icon size="20"><List /></el-icon>
        <div class="mobile-nav-label">任务</div>
      </div>
      <div @click="navigate('/picker')" :style="mobileItemStyle('/picker')">
        <el-icon size="20"><Film /></el-icon>
        <div class="mobile-nav-label">选片</div>
      </div>
      <div @click="navigate('/downloads')" :style="mobileItemStyle('/downloads')">
        <el-icon size="20"><VideoCamera /></el-icon>
        <div class="mobile-nav-label">记录</div>
      </div>
      <div @click="navigate('/settings')" :style="mobileItemStyle('/settings')">
        <el-icon size="20"><Setting /></el-icon>
        <div class="mobile-nav-label">设置</div>
      </div>
    </div>
  </el-container>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Film, List, Setting, VideoCamera } from '@element-plus/icons-vue'

const route = useRoute()
const router = useRouter()
const activeMenu = computed(() => route.path)
const isMobile = ref(false)

onMounted(() => {
  isMobile.value = localStorage.getItem('mobileMode') === 'true'
})

const toggleMobile = () => {
  isMobile.value = !isMobile.value
  localStorage.setItem('mobileMode', String(isMobile.value))
}

const navigate = (path) => {
  router.push(path)
}

const mobileItemStyle = (path) => ({
  textAlign: 'center',
  color: activeMenu.value === path ? '#409EFF' : '#999',
  cursor: 'pointer',
  flex: 1,
})
</script>

<style>
* { margin: 0; padding: 0; box-sizing: border-box; }
body { font-family: 'Helvetica Neue', Helvetica, 'PingFang SC', 'Microsoft YaHei', sans-serif; }

.app-header {
  background: #304156;
  padding: 10px 16px;
  display: flex;
  align-items: center;
}

.app-title {
  color: white;
  font-size: 16px;
  font-weight: bold;
}

.mobile-nav {
  background: white;
  border-top: 1px solid #e0e0e0;
  display: flex;
  justify-content: space-around;
  padding: 8px 0;
}

.mobile-nav-label {
  font-size: 12px;
  margin-top: 2px;
}

@media (max-width: 768px) {
  .el-table { font-size: 12px !important; }
  .el-table th, .el-table td { padding: 8px 5px !important; }
  .el-dialog { width: 95% !important; }
  .el-form-item__label { font-size: 13px !important; }
}
</style>
