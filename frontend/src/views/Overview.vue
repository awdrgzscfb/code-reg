<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { Activity, CloudUpload, Gauge, RefreshCw, ShieldCheck, UserPlus, Users } from 'lucide-vue-next'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Badge } from '@/components/ui/badge'
import { BarChart } from '@/components/ui/chart-bar'
import { LineChart } from '@/components/ui/chart-line'
import { getDashboardSummary, getKeepaliveHistory } from '@/lib/api'

const formatDateTime = (value?: string | null) => {
  if (!value) return '-'
  if (/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(value)) return value
  try {
    const d = new Date(value)
    if (isNaN(d.getTime())) return value
    const pad = (n: number) => String(n).padStart(2, '0')
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
  } catch {
    return value
  }
}

type DashboardSummary = {
  accounts?: {
    total?: number
    oauth_ok?: number
    token_only?: number
    oauth_error?: number
  }
  tokens?: {
    total?: number
    active?: number
    disabled?: number
  }
  keepalive?: {
    running?: boolean
    last_run?: string
    next_run?: string
  }
  register?: {
    running?: boolean
    progress?: {
      total?: number
      done?: number
    }
  }
  sync?: {
    configured?: boolean
    local?: number
    remote?: number
    synced?: number
    pending_upload?: number
    remote_only?: number
    remote_deleted?: number
    error?: string | null
  }
}

const summary = ref<DashboardSummary>({})
const keepaliveChartData = ref<Array<Record<string, string | number>>>([])

const heroStats = computed(() => [
  {
    title: '总账号',
    value: summary.value.accounts?.total ?? 0,
    note: `Token-only ${summary.value.accounts?.token_only ?? 0} 个`,
    icon: Users,
    accent: 'text-sky-500',
  },
  {
    title: 'OAuth 正常',
    value: summary.value.accounts?.oauth_ok ?? 0,
    note: `异常 ${summary.value.accounts?.oauth_error ?? 0} 个`,
    icon: ShieldCheck,
    accent: 'text-emerald-500',
  },
  {
    title: '有效 Token',
    value: summary.value.tokens?.active ?? 0,
    note: `总计 ${summary.value.tokens?.total ?? 0} 个`,
    icon: Activity,
    accent: 'text-indigo-500',
  },
  {
    title: '已禁用',
    value: summary.value.tokens?.disabled ?? 0,
    note: '等待恢复或清理',
    icon: Gauge,
    accent: 'text-amber-500',
  },
])

const accountDistribution = computed(() => [
  { name: 'OAuth 正常', 数量: summary.value.accounts?.oauth_ok ?? 0 },
  { name: 'Token Only', 数量: summary.value.accounts?.token_only ?? 0 },
  { name: '异常', 数量: summary.value.accounts?.oauth_error ?? 0 },
])

onMounted(async () => {
  try {
    const { data } = await getDashboardSummary()
    if (data.ok) {
      summary.value = data
    }
  } catch {
    // ignore
  }

  try {
    const { data } = await getKeepaliveHistory()
    if (data.ok && Array.isArray(data.items)) {
      const recent = data.items.slice(0, 10).reverse()
      const formatTimeOnly = (val: string | number) => {
        const str = String(val)
        // 匹配 YYYY-MM-DD HH:mm:ss 或类似带时间的部分
        const match = str.match(/\s(\d{2}:\d{2}):\d{2}$/) || str.match(/T(\d{2}:\d{2}):\d{2}/)
        if (match) return match[1]
        // 尝试按照 Date 解析并获取本地时间
        try {
          const d = new Date(str)
          if (!isNaN(d.getTime())) {
            const pad = (n: number) => String(n).padStart(2, '0')
            return `${pad(d.getHours())}:${pad(d.getMinutes())}`
          }
        } catch {}
        return str
      }

      keepaliveChartData.value = recent.map((item: Record<string, number | string>) => ({
        time: item.timestamp ? formatTimeOnly(item.timestamp) : '-',
        存活: Number(item.alive || 0),
        失效: Number(item.dead_401 || 0),
        限额: Number(item.quota_limited || 0),
      }))
    }
  } catch {
    // ignore
  }
})
</script>

<template>
  <div class="page-shell">
    <div class="mb-6 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h2 class="text-3xl font-bold tracking-tight">仪表盘</h2>
        <p class="text-muted-foreground mt-2">
          聚合查看注册、保活、Token 与 CPA 同步状态。
        </p>
      </div>
    </div>

    <section class="grid gap-4 xl:grid-cols-4">
      <Card
        v-for="stat in heroStats"
        :key="stat.title"
        class="surface-card"
      >
        <CardHeader class="pb-3">
          <div class="flex items-start justify-between gap-4">
            <div class="space-y-1">
              <CardDescription class="text-xs font-medium uppercase tracking-wider">
                {{ stat.title }}
              </CardDescription>
              <CardTitle class="text-3xl font-semibold tracking-tight">{{ stat.value }}</CardTitle>
            </div>
            <div class="rounded-md bg-muted p-2.5">
              <component :is="stat.icon" class="h-4 w-4" :class="stat.accent" />
            </div>
          </div>
        </CardHeader>
        <CardContent>
          <p class="text-sm text-muted-foreground">{{ stat.note }}</p>
        </CardContent>
      </Card>
    </section>

    <section class="grid gap-4 xl:grid-cols-3">
      <Card class="surface-card">
        <CardHeader>
          <CardDescription>注册任务</CardDescription>
          <CardTitle class="flex items-center gap-2">
            <UserPlus class="h-5 w-5 text-sky-500" />
            {{ summary.register?.running ? '进行中' : '空闲' }}
          </CardTitle>
        </CardHeader>
        <CardContent class="space-y-1 text-sm text-muted-foreground">
          <p>计划总数 {{ summary.register?.progress?.total ?? 0 }} 个</p>
          <p>已完成 {{ summary.register?.progress?.done ?? 0 }} 个</p>
        </CardContent>
      </Card>

      <Card class="surface-card">
        <CardHeader>
          <CardDescription>自动保活</CardDescription>
          <CardTitle class="flex items-center gap-2">
            <RefreshCw class="h-5 w-5 text-emerald-500" />
            {{ summary.keepalive?.running ? '运行中' : '已停止' }}
          </CardTitle>
        </CardHeader>
        <CardContent class="space-y-1 text-sm text-muted-foreground">
          <p>上次执行 {{ formatDateTime(summary.keepalive?.last_run) }}</p>
          <p>下次计划 {{ formatDateTime(summary.keepalive?.next_run) }}</p>
        </CardContent>
      </Card>

      <Card class="surface-card">
        <CardHeader>
          <CardDescription>CPA 同步</CardDescription>
          <CardTitle class="flex items-center gap-2">
            <CloudUpload class="h-5 w-5 text-indigo-500" />
            {{ summary.sync?.configured ? '状态可用' : '未配置' }}
          </CardTitle>
        </CardHeader>
        <CardContent class="space-y-1 text-sm text-muted-foreground">
          <p v-if="summary.sync?.configured">
            本地 {{ summary.sync?.local ?? 0 }} · 远程 {{ summary.sync?.remote ?? 0 }}
          </p>
          <p v-if="summary.sync?.configured">
            已同步 {{ summary.sync?.synced ?? 0 }} · 待上传 {{ summary.sync?.pending_upload ?? 0 }} · 远程已删 {{ summary.sync?.remote_deleted ?? 0 }}
          </p>
          <p v-if="summary.sync?.error" class="text-destructive">{{ summary.sync.error }}</p>
          <p v-else-if="!summary.sync?.configured">配置后可查看同步差异与待处理数量。</p>
        </CardContent>
      </Card>
    </section>

    <section class="grid gap-4 2xl:grid-cols-[minmax(0,1.2fr)_minmax(0,0.8fr)]">
      <Card class="surface-card">
        <CardHeader>
          <CardTitle>保活状态趋势</CardTitle>
          <CardDescription>最近 10 次保活周期中的存活、失效与限额变化。</CardDescription>
        </CardHeader>
        <CardContent class="overflow-visible">
          <div class="mb-3 flex flex-wrap gap-2">
            <Badge variant="success">存活</Badge>
            <Badge variant="destructive">失效</Badge>
            <Badge variant="warning">限额</Badge>
          </div>
          <LineChart
            v-if="keepaliveChartData.length > 0"
            :data="keepaliveChartData"
            index="time"
            :categories="['存活', '失效', '限额']"
            :colors="['#10b981', '#ef4444', '#f59e0b']"
            :show-legend="false"
            :margin="{ top: 10, bottom: 40, left: 40, right: 10 }"
            class="h-[300px] w-full chart-container"
          />
          <div v-else class="flex h-[300px] items-center justify-center rounded-md border border-dashed text-sm text-muted-foreground">
            还没有可视化数据，执行一次保活后这里会自动生成趋势。
          </div>
        </CardContent>
      </Card>

      <Card class="surface-card">
        <CardHeader>
          <CardTitle>账号状态分布</CardTitle>
          <CardDescription>当前账号库中的 OAuth、Token Only 与异常状态占比。</CardDescription>
        </CardHeader>
        <CardContent class="overflow-visible">
          <BarChart
            :data="accountDistribution"
            index="name"
            :categories="['数量']"
            :colors="['#3b82f6']"
            :show-legend="false"
            :rounded-corners="4"
            :margin="{ top: 10, bottom: 40, left: 40, right: 10 }"
            class="h-[300px] w-full chart-container"
          />
        </CardContent>
      </Card>
    </section>
  </div>
</template>

<style scoped>
.chart-container :deep(.vis-xy-container),
.chart-container :deep(svg) {
  overflow: visible !important;
}
</style>
