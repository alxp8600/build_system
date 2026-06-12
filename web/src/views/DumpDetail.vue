<template>
  <div v-loading="loading">
    <el-page-header @back="$router.back()" :title="`Dump #${id}`" content="Dump 详情" />
    <el-row :gutter="16" style="margin-top:12px">
      <el-col :span="14">
        <el-card><template #header>元信息</template>
          <div class="kv" v-if="d.id">
            <div class="k">产品/版本</div><div>{{ d.product }} / {{ d.version }}</div>
            <div class="k">平台</div><div>{{ d.platform }}</div>
            <div class="k">build_id</div><div class="mono">{{ d.build_id || '-' }}</div>
            <div class="k">device_id</div><div class="mono">{{ d.device_id }}</div>
            <div class="k">user_id</div><div>{{ d.user_id || '-' }}</div>
            <div class="k">signature</div><div class="mono">{{ d.crash_signature || '-' }}</div>
            <div class="k">发生时间</div><div>{{ d.occurred_at }}</div>
            <div class="k">关联 issue</div><div>{{ d.issue_url || '-' }}</div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="10">
        <el-card><template #header>操作</template>
          <el-button type="primary" @click="dl('dmp')">下载 .dmp (已解密解压)</el-button>
          <el-button @click="dl('raw')">下载原始包</el-button>
          <el-divider />
          <el-button type="warning" @click="resym">尝试符号化</el-button>
          <el-divider />
          <el-input v-model="issue" placeholder="关联 issue URL" />
          <el-button @click="link" type="primary" plain style="margin-top:8px">绑定 issue</el-button>
        </el-card>
      </el-col>
    </el-row>

    <el-card v-if="d.stack_summary" style="margin-top:16px">
      <template #header>符号化结果</template>
      <pre class="log-preview">{{ d.stack_summary }}</pre>
    </el-card>
  </div>
</template>
<script setup>
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { dumps } from '../api'
import { ElMessage } from 'element-plus'

const route = useRoute(); const id = route.params.id
const d = ref({}); const loading = ref(false); const issue = ref('')

async function load() { loading.value = true; try { d.value = await dumps.get(id); issue.value = d.value.issue_url || '' } finally { loading.value = false } }
function dl(kind) {
  const u = kind === 'dmp' ? dumps.downloadDmp(id) : dumps.downloadRaw(id)
  const token = localStorage.getItem('token')
  fetch(u, { headers: { Authorization: `Bearer ${token}` } }).then(r => r.blob()).then(blob => {
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob)
    a.download = `dump-${id}.${kind === 'dmp' ? 'dmp' : 'enc'}`; a.click()
  })
}
async function resym() { await dumps.resymbolicate(id); ElMessage.success('已触发，请稍后刷新'); setTimeout(load, 2000) }
async function link() { await dumps.linkIssue(id, issue.value); ElMessage.success('已绑定'); load() }
onMounted(load)
</script>