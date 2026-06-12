<template>
  <div class="login-wrap">
    <el-card class="login-card">
      <h2>SDK 构建/日志/Dump 管理</h2>
      <el-form :model="form" @submit.prevent="onSubmit">
        <el-form-item label="邮箱">
          <el-input v-model="form.email" autocomplete="username" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input v-model="form.password" type="password" autocomplete="current-password" @keyup.enter="onSubmit" />
        </el-form-item>
        <el-button type="primary" :loading="loading" @click="onSubmit" style="width: 100%">登录</el-button>
        <p style="color:#999;font-size:12px;margin-top:12px">默认管理员: admin@local / admin123</p>
      </el-form>
    </el-card>
  </div>
</template>
<script setup>
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { auth } from '../api'
import { ElMessage } from 'element-plus'

const form = reactive({ email: 'admin@local', password: 'admin123' })
const loading = ref(false)
const router = useRouter()

async function onSubmit() {
  loading.value = true
  try {
    const r = await auth.login(form.email, form.password)
    localStorage.setItem('token', r.access_token)
    localStorage.setItem('user', JSON.stringify({ name: r.name, role: r.role }))
    ElMessage.success(`欢迎 ${r.name}`)
    router.push('/dashboard')
  } finally { loading.value = false }
}
</script>
<style scoped>
.login-wrap { display: flex; align-items: center; justify-content: center; height: 100vh; background: linear-gradient(135deg, #4facfe, #00f2fe); }
.login-card { width: 380px; padding: 16px; }
.login-card h2 { margin: 0 0 16px 0; }
</style>