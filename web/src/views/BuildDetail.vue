<template>
  <div v-loading="loading">
    <el-page-header @back="$router.back()" :title="b.full_version" content="构建详情" />
    <el-row :gutter="16" style="margin-top:12px">
      <el-col :span="14">
        <el-card><template #header>基本信息</template>
          <div class="kv">
            <div class="k">build_key</div><div class="mono">{{ b.build_key }}</div>
            <div class="k">产品 / 通道</div><div>{{ b.product }} / <el-tag size="small">{{ b.channel }}</el-tag></div>
            <div class="k">版本</div><div>{{ b.version }} (build {{ b.build_id }})</div>
            <div class="k">分支</div><div>{{ b.git_branch }}</div>
            <div class="k">commit</div><div class="mono">{{ b.git_commit }}</div>
            <div class="k">tag</div><div>{{ b.git_tag || '-' }}</div>
            <div class="k">状态</div><div><el-tag :type="b.status==='ready'?'success':'info'">{{ b.status }}</el-tag></div>
            <div class="k">时间</div><div>{{ b.created_at }}</div>
          </div>
        </el-card>
      </el-col>
      <el-col :span="10">
        <el-card><template #header>操作</template>
          <el-button v-if="canPromote && b.status==='ready'" type="warning" @click="promote">提级到其它通道</el-button>
        </el-card>
      </el-col>
    </el-row>

    <el-card style="margin-top:16px">
      <template #header>产物列表</template>
      <el-table :data="b.artifacts || []" size="small">
        <el-table-column prop="filename" label="文件" min-width="240" />
        <el-table-column prop="platform" label="平台" width="100" />
        <el-table-column prop="kind" label="类型" width="100">
          <template #default="{ row }">
            <el-tag :type="row.kind==='symbol'?'warning':row.kind==='binary'?'primary':''" size="small">{{ row.kind }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="arch" label="架构" width="100" />
        <el-table-column label="大小" width="120"><template #default="{ row }">{{ humanSize(row.size) }}</template></el-table-column>
        <el-table-column label="sha256" min-width="160"><template #default="{ row }"><span class="mono">{{ row.sha256?.slice(0,16) }}…</span></template></el-table-column>
        <el-table-column label="下载" width="100">
          <template #default="{ row }">
            <el-button link type="primary" :href="downloadUrl(row)" target="_blank">下载</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>
  </div>
</template>
<script setup>
import { onMounted, ref, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { builds } from '../api'
import { ElMessage, ElMessageBox } from 'element-plus'

const route = useRoute(), router = useRouter()
const b = ref({}); const loading = ref(false)
const user = JSON.parse(localStorage.getItem('user') || '{}')
const canPromote = computed(() => ['admin', 'release'].includes(user.role))

function humanSize(s) { if (!s) return '-'; const u = ['B','KB','MB','GB']; let i = 0; while (s > 1024 && i < u.length-1) { s /= 1024; i++ } return s.toFixed(1) + u[i] }
function downloadUrl(art) {
  return builds.downloadUrl(b.value.build_key, art.id) + `?_=${Date.now()}`
}
async function load() { loading.value = true; try { b.value = await builds.get(route.params.key) } finally { loading.value = false } }
async function promote() {
  const { value } = await ElMessageBox.prompt('目标通道', '提级', {
    inputPlaceholder: 'staging|approver=zhangsan|reason=回归通过'
  })
  const parts = Object.fromEntries(value.split('|').map(s => s.includes('=') ? s.split('=') : ['to_channel', s]))
  const nb = await builds.promote(b.value.build_key, { to_channel: parts.to_channel, approver: parts.approver, reason: parts.reason })
  ElMessage.success('已生成新版本 ' + nb.full_version)
  router.push(`/builds/${nb.build_key}`)
}
onMounted(load)
</script>