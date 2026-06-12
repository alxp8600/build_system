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
        <el-form-item label="signature"><el-input v-model="q.signature" clearable /></el-form-item>
        <el-button type="primary" @click="reload">查询</el-button>
      </el-form>
    </div>

    <el-table :data="rows" v-loading="loading" size="small" stripe>
      <el-table-column prop="id" label="ID" width="70" />
      <el-table-column prop="product" label="产品" width="100" />
      <el-table-column prop="version" label="版本" width="120" />
      <el-table-column prop="platform" label="平台" width="80" />
      <el-table-column label="signature" min-width="200">
        <template #default="{ row }"><span class="mono">{{ row.crash_signature || '-' }}</span></template>
      </el-table-column>
      <el-table-column prop="symbolicated" label="已符号化" width="90">
        <template #default="{ row }"><el-tag size="small" :type="row.symbolicated?'success':'info'">{{ row.symbolicated ? '是' : '否' }}</el-tag></template>
      </el-table-column>
      <el-table-column prop="occurred_at" label="发生时间" width="180" />
      <el-table-column prop="uploaded_at" label="上传时间" width="180" />
      <el-table-column label="操作" width="200">
        <template #default="{ row }">
          <el-button link type="primary" @click="$router.push(`/dumps/${row.id}`)">详情</el-button>
          <el-button link @click="dl('dmp', row)">.dmp</el-button>
          <el-button link @click="dl('raw', row)">原始</el-button>
        </template>
      </el-table-column>
    </el-table>
  </div>
</template>
<script setup>
import { onMounted, reactive, ref } from 'vue'
import { dumps } from '../api'

const q = reactive({ product:'', platform:'', version:'', signature:'', page:1, page_size:50 })
const rows = ref([]); const loading = ref(false)

async function reload() {
  loading.value = true
  try {
    const params = Object.fromEntries(Object.entries(q).filter(([_,v]) => v!=='' && v!=null))
    rows.value = await dumps.list(params)
  } finally { loading.value = false }
}
function dl(kind, row) {
  const u = kind === 'dmp' ? dumps.downloadDmp(row.id) : dumps.downloadRaw(row.id)
  const token = localStorage.getItem('token')
  fetch(u, { headers: { Authorization: `Bearer ${token}` } }).then(r => r.blob()).then(blob => {
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob)
    a.download = `dump-${row.id}.${kind === 'dmp' ? 'dmp' : 'enc'}`; a.click()
  })
}
onMounted(reload)
</script>