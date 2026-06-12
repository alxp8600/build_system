<template>
  <el-container class="app-layout">
    <el-aside width="220px" class="app-aside">
      <div class="logo">🎯 SDK Portal</div>
      <el-menu :default-active="route.path" router background-color="#001529" text-color="#fff" active-text-color="#1890ff">
        <el-menu-item index="/dashboard"><el-icon><Odometer /></el-icon><span>仪表盘</span></el-menu-item>
        <el-menu-item index="/builds"><el-icon><Box /></el-icon><span>编译产物</span></el-menu-item>
        <el-menu-item index="/logs"><el-icon><Document /></el-icon><span>客户端日志</span></el-menu-item>
        <el-menu-item index="/dumps"><el-icon><Warning /></el-icon><span>崩溃 Dump</span></el-menu-item>
        <el-menu-item v-if="user.role === 'admin'" index="/admin"><el-icon><Setting /></el-icon><span>系统管理</span></el-menu-item>
      </el-menu>
    </el-aside>
    <el-container>
      <el-header class="app-header">
        <div>{{ pageTitle }}</div>
        <el-dropdown @command="onCmd">
          <span>{{ user.name }} <el-tag size="small">{{ user.role }}</el-tag></span>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item command="logout">退出登录</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </el-header>
      <el-main class="app-main"><router-view /></el-main>
    </el-container>
  </el-container>
</template>
<script setup>
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Odometer, Box, Document, Warning, Setting } from '@element-plus/icons-vue'

const route = useRoute()
const router = useRouter()
const user = JSON.parse(localStorage.getItem('user') || '{"name":"anonymous","role":"viewer"}')

const titleMap = { '/dashboard': '仪表盘', '/builds': '编译产物', '/logs': '客户端日志', '/dumps': '崩溃 Dump', '/admin': '系统管理' }
const pageTitle = computed(() => {
  for (const k of Object.keys(titleMap)) if (route.path.startsWith(k)) return titleMap[k]
  return ''
})

function onCmd(c) {
  if (c === 'logout') {
    localStorage.clear()
    router.push('/login')
  }
}
</script>