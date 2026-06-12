<template>
  <div>
    <el-tabs v-model="tab">
      <el-tab-pane label="用户管理" name="users">
        <el-button type="primary" size="small" @click="showCreate = true" style="margin-bottom:8px">新建用户</el-button>
        <el-table :data="users" size="small" stripe>
          <el-table-column prop="id" label="ID" width="60" />
          <el-table-column prop="email" label="邮箱" />
          <el-table-column prop="name" label="名称" />
          <el-table-column prop="role" label="角色" width="100">
            <template #default="{ row }"><el-tag size="small">{{ row.role }}</el-tag></template>
          </el-table-column>
          <el-table-column prop="active" label="状态" width="80">
            <template #default="{ row }"><el-tag size="small" :type="row.active?'success':'danger'">{{ row.active ? '启用' : '禁用' }}</el-tag></template>
          </el-table-column>
          <el-table-column prop="created_at" label="创建时间" width="180" />
          <el-table-column label="操作" width="100">
            <template #default="{ row }"><el-button v-if="row.active" link type="danger" @click="disable(row)">禁用</el-button></template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <el-tab-pane label="审计日志" name="audit">
        <el-table :data="audit" size="small" stripe>
          <el-table-column prop="id" label="ID" width="70" />
          <el-table-column prop="created_at" label="时间" width="180" />
          <el-table-column prop="user_id" label="user_id" width="90" />
          <el-table-column prop="action" label="action" width="180" />
          <el-table-column prop="target" label="目标" min-width="200" />
          <el-table-column prop="ip" label="IP" width="140" />
          <el-table-column prop="extra" label="额外" min-width="200">
            <template #default="{ row }"><span class="mono">{{ JSON.stringify(row.extra || {}) }}</span></template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <el-tab-pane label="存储 / 维护" name="ops">
        <el-card><template #header>存储统计</template>
          <pre class="mono">{{ JSON.stringify(stats, null, 2) }}</pre>
          <el-button @click="loadStats">刷新</el-button>
          <el-button type="warning" @click="runRetention">立即执行保留策略</el-button>
        </el-card>
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="showCreate" title="新建用户" width="420px">
      <el-form :model="form" label-width="80px">
        <el-form-item label="邮箱"><el-input v-model="form.email" /></el-form-item>
        <el-form-item label="名称"><el-input v-model="form.name" /></el-form-item>
        <el-form-item label="密码"><el-input v-model="form.password" type="password" /></el-form-item>
        <el-form-item label="角色">
          <el-select v-model="form.role">
            <el-option v-for="r in ['admin','release','dev','viewer','ci']" :key="r" :label="r" :value="r" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showCreate = false">取消</el-button>
        <el-button type="primary" @click="create">创建</el-button>
      </template>
    </el-dialog>
  </div>
</template>
<script setup>
import { onMounted, reactive, ref, watch } from 'vue'
import { admin } from '../api'
import { ElMessage } from 'element-plus'

const tab = ref('users')
const users = ref([]); const audit = ref([]); const stats = ref({})
const showCreate = ref(false)
const form = reactive({ email:'', name:'', password:'', role:'viewer' })

async function loadUsers() { users.value = await admin.users() }
async function loadAudit() { audit.value = await admin.audit({ limit: 200 }) }
async function loadStats() { stats.value = await admin.stats() }

async function create() {
  await admin.createUser(form)
  ElMessage.success('已创建')
  showCreate.value = false
  loadUsers()
}
async function disable(row) { await admin.disableUser(row.id); ElMessage.success('已禁用'); loadUsers() }
async function runRetention() { const r = await admin.retention(); ElMessage.success(`已清理 ${r.removed} 项`) }

watch(tab, t => { if (t==='audit') loadAudit(); if (t==='ops') loadStats() })
onMounted(loadUsers)
</script>