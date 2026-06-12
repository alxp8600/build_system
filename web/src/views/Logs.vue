<template>
  <div>
    <div class="filter-bar">
      <el-form inline @submit.prevent="reload">
        <el-form-item label="产品"><el-input v-model="q.product" clearable /></el-form-item>
        <el-form-item label="平台">
          <el-select v-model="q.platform" clearable style="width:120px" placeholder="全部">
            <el-option v-for="p in ['android','ios','windows','macos','linux']" :key="p" :label="p" :value="p" />
          </el-select>
        </el-form-item>
        <el-form-item label="版本"><el-input v-model="q.version" clearable /></el-form-item>
        <el-form-item label="device_id"><el-input v-model="q.device_id" clearable /></el-form-item>
        <el-form-item label="user_id"><el-input v-model="q.user_id" clearable /></el-form-item>
        <el-form-item label="时间">
          <el-date-picker v-model="dr" type="datetimerange" value-format="X" />
        </el-form-item>
        <el-button type="primary" @click="reload">查询</el-button>
      </el-form>
    </div>

    <el-table :data="rows" v-loading="loading" size="small" stripe>
      <el-table-column prop="id" label="ID" width="80" />
      <el-table-column prop="product" label="产品" width="100" />
      <el-table-column prop="version" label="版本" width="120" />
      <el-table-column prop="platform" label="平台" width="90" />
      <el-table-column prop="device_id" label="device" min-width="140"><template #default="{ row }"><span class="mono">{{ row.device_id?.slice(0,12) }}</span></template></el-table-column>
      <el-table-column prop="user_id" label="user" width="120" />
      <el-table-column prop="occurred_at" label="发生时间" width="180" />
      <el-table-column label="大小" width="100"><template #default="{ row }">{{ humanSize(row.size) }}</template></el-table-column>
      <el-table-column prop="uploaded_at" label="上传时间" width="180" />
      <el-table-column label="操作" width="180">
        <template #default="{ row }">
          <el-button link type="primary" @click="$router.push(`/logs/${row.id}`)">预览</el-button>
          <el-button link @click="dl('plain', row)">明文</el-button>
          <el-button link @click="dl('raw', row)">原始</el-button>
        </template>
      </el-table-column>
    </el-table>
  </div>
</template>
<script setup>
import { onMounted, reactive, ref, watch } from 'vue'
import { logs } from '../api'

const q = reactive({ product: '', platform: '', version: '', device_id: '', user_id: '', start_ts: '', end_ts: '', page: 1, page_size: 50 })
const dr = ref(null)
const rows = ref([]); const loading = ref(false)
function humanSize(s) { if (!s) return '-'; const u=['B','KB','MB','GB']; let i=0; while (s>1024 && i<u.length-1) { s/=1024; i++ } return s.toFixed(1)+u[i] }

watch(dr, v => { q.start_ts = v?.[0] || ''; q.end_ts = v?.[1] || '' })

async function reload() {
  loading.value = true
  try {
    const params = Object.fromEntries(Object.entries(q).filter(([_,v]) => v!=='' && v!=null))
    rows.value = await logs.list(params)
  } finally { loading.value = false }
}
function dl(kind, row) {
  const u = kind === 'plain' ? logs.downloadPlain(row.id) : logs.downloadRaw(row.id)
  const token = localStorage.getItem('token')
  // 使用 fetch 添加 Authorization，再转换为 blob 下载
  fetch(u, { headers: { Authorization: `Bearer ${token}` } }).then(r => r.blob()).then(blob => {
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob)
    a.download = `log-${row.id}.${kind === 'plain' ? 'log' : 'enc'}`; a.click()
  })
}
onMounted(reload)
</script>