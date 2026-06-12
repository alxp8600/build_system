<template>
  <div>
    <el-row :gutter="16">
      <el-col :span="6"><el-card><div class="k">构建总数</div><div class="v">{{ stats.builds ?? '-' }}</div></el-card></el-col>
      <el-col :span="6"><el-card><div class="k">日志总数</div><div class="v">{{ stats.logs ?? '-' }}</div></el-card></el-col>
      <el-col :span="6"><el-card><div class="k">Dump 总数</div><div class="v">{{ stats.dumps ?? '-' }}</div></el-card></el-col>
      <el-col :span="6"><el-card><div class="k">存储后端</div><div class="v" style="font-size:18px">{{ stats.storage_backend ?? '-' }}</div></el-card></el-col>
    </el-row>

    <el-card style="margin-top:16px">
      <template #header>最近编译</template>
      <el-table :data="builds" size="small">
        <el-table-column prop="full_version" label="版本" />
        <el-table-column prop="product" label="产品" width="120" />
        <el-table-column prop="channel" label="通道" width="100">
          <template #default="{ row }"><el-tag :type="chTag(row.channel)" size="small">{{ row.channel }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="git_branch" label="分支" />
        <el-table-column prop="git_commit" label="commit" width="100">
          <template #default="{ row }"><span class="mono">{{ row.git_commit?.slice(0, 7) }}</span></template>
        </el-table-column>
        <el-table-column prop="created_at" label="时间" width="180" />
        <el-table-column label="操作" width="120">
          <template #default="{ row }"><el-button link type="primary" @click="$router.push(`/builds/${row.build_key}`)">详情</el-button></template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-card style="margin-top:16px">
      <template #header>Top 崩溃 (近 7 天)</template>
      <el-table :data="topCrashes" size="small">
        <el-table-column prop="crash_signature" label="signature"><template #default="{ row }"><span class="mono">{{ row.crash_signature }}</span></template></el-table-column>
        <el-table-column prop="count" label="次数" width="100" />
        <el-table-column prop="last_seen" label="最近一次" width="200" />
      </el-table>
    </el-card>
  </div>
</template>
<script setup>
import { onMounted, ref } from 'vue'
import { admin, builds as buildsApi, dumps as dumpsApi } from '../api'

const stats = ref({})
const builds = ref([])
const topCrashes = ref([])

const chTag = c => ({ release: 'success', staging: 'warning', test: 'info', dev: '' }[c] || '')

onMounted(async () => {
  try { stats.value = await admin.stats() } catch {}
  builds.value = await buildsApi.list({ page: 1, page_size: 10 })
  // 取第一个产品试 top
  const p = builds.value[0]?.product
  if (p) {
    try { topCrashes.value = await dumpsApi.top(p, 7) } catch {}
  }
})
</script>
<style scoped>
.k { color: #909399; font-size: 13px; }
.v { font-size: 28px; font-weight: 600; margin-top: 6px; }
</style>