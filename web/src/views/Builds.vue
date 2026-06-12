<template>
  <div>
    <div class="filter-bar">
      <el-form inline @submit.prevent="reload">
        <el-form-item label="产品"><el-input v-model="q.product" clearable placeholder="rtc-sdk" /></el-form-item>
        <el-form-item label="通道">
          <el-select v-model="q.channel" clearable style="width:120px" placeholder="全部">
            <el-option v-for="c in ['dev','test','staging','release']" :key="c" :label="c" :value="c" />
          </el-select>
        </el-form-item>
        <el-form-item label="版本"><el-input v-model="q.version" clearable placeholder="1.2.0" /></el-form-item>
        <el-form-item label="关键字"><el-input v-model="q.keyword" clearable placeholder="commit/branch/版本号" /></el-form-item>
        <el-button type="primary" @click="reload">查询</el-button>
      </el-form>
    </div>

    <el-table :data="rows" v-loading="loading" size="small" stripe>
      <el-table-column prop="full_version" label="完整版本" min-width="240">
        <template #default="{ row }">
          <el-link type="primary" @click="$router.push(`/builds/${row.build_key}`)">{{ row.full_version }}</el-link>
        </template>
      </el-table-column>
      <el-table-column prop="product" label="产品" width="120" />
      <el-table-column prop="channel" label="通道" width="100">
        <template #default="{ row }"><el-tag :type="chTag(row.channel)" size="small">{{ row.channel }}</el-tag></template>
      </el-table-column>
      <el-table-column prop="git_branch" label="分支" width="160" />
      <el-table-column label="commit" width="100">
        <template #default="{ row }"><span class="mono">{{ row.git_commit?.slice(0, 7) }}</span></template>
      </el-table-column>
      <el-table-column label="产物" width="200">
        <template #default="{ row }">
          <el-tag v-for="a in (row.artifacts || []).slice(0,4)" :key="a.id || a.filename" size="small" style="margin-right:4px">{{ a.platform }}-{{ a.kind }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="status" label="状态" width="100">
        <template #default="{ row }"><el-tag :type="row.status==='ready'?'success':'info'" size="small">{{ row.status }}</el-tag></template>
      </el-table-column>
      <el-table-column prop="created_at" label="时间" width="180" />
      <el-table-column label="操作" width="180">
        <template #default="{ row }">
          <el-button link type="primary" @click="$router.push(`/builds/${row.build_key}`)">详情</el-button>
          <el-button v-if="canPromote && row.status==='ready'" link type="warning" @click="promote(row)">提级</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-pagination
      style="margin-top:12px; justify-content:flex-end; display:flex"
      :current-page="q.page" :page-size="q.page_size"
      layout="prev, pager, next" :total="rows.length === q.page_size ? q.page * q.page_size + 1 : q.page * q.page_size"
      @current-change="p => { q.page = p; reload() }"
    />
  </div>
</template>
<script setup>
import { onMounted, reactive, ref, computed } from 'vue'
import { builds } from '../api'
import { ElMessage, ElMessageBox } from 'element-plus'

const q = reactive({ product: '', channel: '', version: '', keyword: '', page: 1, page_size: 20 })
const rows = ref([])
const loading = ref(false)
const user = JSON.parse(localStorage.getItem('user') || '{}')
const canPromote = computed(() => ['admin', 'release'].includes(user.role))
const chTag = c => ({ release: 'success', staging: 'warning', test: 'info', dev: '' }[c] || '')

async function reload() {
  loading.value = true
  try {
    const params = Object.fromEntries(Object.entries(q).filter(([_, v]) => v !== '' && v !== null))
    rows.value = await builds.list(params)
  } finally { loading.value = false }
}
async function promote(row) {
  try {
    const { value } = await ElMessageBox.prompt('目标通道 (test/staging/release)，release 需审批人', '提级', {
      inputPlaceholder: 'staging|approver=zhangsan|reason=回归通过'
    })
    const parts = Object.fromEntries(value.split('|').map(s => s.includes('=') ? s.split('=') : ['to_channel', s]))
    const payload = { to_channel: parts.to_channel, approver: parts.approver || null, reason: parts.reason || null }
    await builds.promote(row.build_key, payload)
    ElMessage.success('已提级')
    reload()
  } catch {}
}
onMounted(reload)
</script>