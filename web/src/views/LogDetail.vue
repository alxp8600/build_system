<template>
  <div v-loading="loading">
    <el-page-header @back="$router.back()" :title="`Log #${id}`" content="日志详情" />
    <el-row :gutter="16" style="margin-top:12px">
      <el-col :span="12">
        <el-card><template #header>元信息</template>
          <div class="kv" v-if="info.id">
            <div class="k">产品/版本</div><div>{{ info.product }} / {{ info.version }}</div>
            <div class="k">平台</div><div>{{ info.platform }}</div>
            <div class="k">device_id</div><div class="mono">{{ info.device_id }}</div>
            <div class="k">user_id</div><div>{{ info.user_id || '-' }}</div>
            <div class="k">发生时间</div><div>{{ info.occurred_at }}</div>
            <div class="k">上传时间</div><div>{{ info.uploaded_at }}</div>
            <div class="k">SDK 版本</div><div>{{ info.sdk_version || '-' }}</div>
            <div class="k">大小 / sha256</div><div>{{ humanSize(info.size) }} / <span class="mono">{{ info.sha256?.slice(0,16) }}…</span></div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="12">
        <el-card><template #header>下载 / 操作</template>
          <p>服务端会自动 <b>解密 + 解压</b>，可下载明文日志：</p>
          <el-button type="primary" @click="dl('plain')">下载明文 .log</el-button>
          <el-button @click="dl('raw')">下载原始加密包</el-button>
          <el-divider />
          <el-input v-model="tail" type="number" style="width:120px" placeholder="尾部行数" />
          <el-button @click="loadPreview" type="primary" plain style="margin-left:8px">刷新预览</el-button>
        </el-card>
      </el-col>
    </el-row>

    <el-card style="margin-top:16px">
      <template #header>日志预览 (尾部 {{ tail }} 行)</template>
      <pre class="log-preview">{{ previewText }}</pre>
    </el-card>
  </div>
</template>
<script setup>
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { logs } from '../api'

const route = useRoute()
const id = route.params.id
const info = ref({}); const previewText = ref(''); const tail = ref(200); const loading = ref(false)
function humanSize(s) { if (!s) return '-'; const u=['B','KB','MB','GB']; let i=0; while (s>1024 && i<u.length-1) { s/=1024; i++ } return s.toFixed(1)+u[i] }

async function load() {
  loading.value = true
  try {
    info.value = await logs.get(id)
    await loadPreview()
  } finally { loading.value = false }
}
async function loadPreview() {
  const r = await logs.preview(id, tail.value)
  previewText.value = r.text || '(空)'
}
function dl(kind) {
  const u = kind === 'plain' ? logs.downloadPlain(id) : logs.downloadRaw(id)
  const token = localStorage.getItem('token')
  fetch(u, { headers: { Authorization: `Bearer ${token}` } }).then(r => r.blob()).then(blob => {
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob)
    a.download = `log-${id}.${kind === 'plain' ? 'log' : 'enc'}`; a.click()
  })
}
onMounted(load)
</script>