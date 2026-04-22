<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Switch } from '@/components/ui/switch'
import { Label } from '@/components/ui/label'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { startKeepalive, stopKeepalive, getKeepaliveStatus } from '@/lib/api'
import { useConfigStore } from '@/store/config'
import { toast } from 'vue-sonner'
import { Play, RefreshCw } from 'lucide-vue-next'

const configStore = useConfigStore()
const status = ref<any>({})
const running = ref(false)

// Config fields
const enabled = ref(false)
const interval = ref(3600)
const targetCount = ref(20)
const probeEnabled = ref(false)
const maxProbe = ref(150)
const probeWorkers = ref(5)
const registerWorkers = ref(3)
const quotaAction = ref('disable')
const delete401 = ref(true)
const autoReenable = ref(true)
const isSaving = ref(false)

const resolveProbeEnabled = (config: Record<string, any>) => {
  if (typeof config.keepalive_probe_usage === 'boolean') return config.keepalive_probe_usage
  if (typeof config.keepalive_probe_enabled === 'boolean') return config.keepalive_probe_enabled
  return false
}

const applyConfig = (c: Record<string, any>) => {
  enabled.value = !!c.keepalive_enabled
  interval.value = c.keepalive_interval || 3600
  targetCount.value = c.keepalive_target_count ?? 20
  probeEnabled.value = resolveProbeEnabled(c)
  maxProbe.value = c.keepalive_max_probe ?? 150
  probeWorkers.value = c.keepalive_probe_workers ?? 5
  registerWorkers.value = c.keepalive_register_workers ?? 3
  quotaAction.value = c.keepalive_quota_action || 'disable'
  delete401.value = c.keepalive_delete_401 !== false
  autoReenable.value = c.keepalive_auto_reenable !== false
}

const reloadConfig = async () => {
  await configStore.fetchConfig()
  applyConfig(configStore.config)
}

onMounted(async () => {
  await refreshStatus()
  await reloadConfig()
})

const refreshStatus = async () => {
  try {
    const { data } = await getKeepaliveStatus()
    status.value = data
    running.value = data.running
  } catch { /* silent */ }
}

const handleStart = async () => {
  try {
    await startKeepalive()
    running.value = true
    toast.success('保活已启动')
    await refreshStatus()
  } catch (err: any) {
    toast.error(err.response?.data?.error || '启动失败')
  }
}

const handleStop = async () => {
  try {
    await stopKeepalive()
    running.value = false
    toast.info('保活已停止')
    await refreshStatus()
  } catch (err: any) {
    toast.error(err.response?.data?.error || '停止失败')
  }
}

const handleSave = async () => {
  isSaving.value = true
  try {
    const nextProbeEnabled = probeEnabled.value
    const latestConfig = await configStore.savePartialConfig({
      keepalive_enabled: enabled.value,
      keepalive_interval: interval.value,
      keepalive_target_count: targetCount.value,
      keepalive_probe_usage: nextProbeEnabled,
      keepalive_probe_enabled: nextProbeEnabled,
      keepalive_max_probe: maxProbe.value,
      keepalive_probe_workers: probeWorkers.value,
      keepalive_register_workers: registerWorkers.value,
      keepalive_quota_action: quotaAction.value,
      keepalive_delete_401: delete401.value,
      keepalive_auto_reenable: autoReenable.value,
    })
    applyConfig(latestConfig)
    toast.success('保活配置已保存')
  } catch (err: any) {
    toast.error(err.message)
  } finally {
    isSaving.value = false
  }
}
</script>

<template>
  <div class="page-shell">
    <div class="mb-6 flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
      <div>
        <h2 class="text-3xl font-bold tracking-tight">自动保活</h2>
        <p class="text-muted-foreground mt-2">管理自动保活服务，配置检测与补号参数。</p>
      </div>
      <div class="flex items-center gap-3">
        <span v-if="running" class="inline-flex items-center gap-1.5 text-sm font-medium text-emerald-600">
          <span class="h-2 w-2 rounded-full bg-emerald-500 animate-pulse" />运行中
        </span>
        <span v-else class="text-sm text-muted-foreground">已停止</span>
        <Button v-if="!running" @click="handleStart" size="sm" class="gap-1.5">
          <Play class="h-3.5 w-3.5" /> 启动保活
        </Button>
        <Button v-else variant="destructive" @click="handleStop" size="sm">
          停止
        </Button>
        <Button variant="ghost" size="sm" @click="refreshStatus">
          <RefreshCw class="h-3.5 w-3.5" />
        </Button>
      </div>
    </div>

    <!-- Status Summary -->
    <div class="grid gap-4 md:grid-cols-3" v-if="status.last_result">
      <Card class="surface-card">
        <CardContent class="pt-4">
          <p class="text-sm text-muted-foreground mb-1">上次检测</p>
          <p class="font-medium">{{ status.last_result.total_checked || 0 }} 个账号</p>
        </CardContent>
      </Card>
      <Card class="surface-card">
        <CardContent class="pt-4">
          <p class="text-sm text-muted-foreground mb-1">存活/失效</p>
          <p class="font-medium">
            <span class="text-emerald-500">{{ status.last_result.alive || 0 }}</span> /
            <span class="text-red-500">{{ status.last_result.dead_401 || 0 }}</span>
          </p>
        </CardContent>
      </Card>
      <Card class="surface-card">
        <CardContent class="pt-4">
          <p class="text-sm text-muted-foreground mb-1">补充注册</p>
          <p class="font-medium">{{ status.last_result.registered || 0 }} 个</p>
        </CardContent>
      </Card>
    </div>

    <!-- Config -->
    <Card class="surface-card">
      <CardHeader>
        <CardTitle>保活配置</CardTitle>
        <CardDescription>集中配置保活间隔、探测方式、并发与账号清理策略。</CardDescription>
      </CardHeader>
      <CardContent class="grid gap-6">
        <div class="flex items-center space-x-2">
          <Switch :checked="enabled" @update:checked="enabled = $event" id="ka-enable" />
          <Label for="ka-enable">启用自动保活</Label>
        </div>

        <div class="grid gap-4 md:grid-cols-3 items-end">
          <div class="grid gap-2">
            <Label>保活间隔（秒）</Label>
            <Input type="number" v-model.number="interval" :min="300" />
          </div>
          <div class="grid gap-2">
            <Label>目标账号数量</Label>
            <Input type="number" v-model.number="targetCount" :min="0" />
          </div>
          <div class="grid gap-2">
            <Label>限额处理</Label>
            <Select v-model="quotaAction">
              <SelectTrigger><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="disable">禁用（等恢复）</SelectItem>
                <SelectItem value="delete">直接删除</SelectItem>
              </SelectContent>
            </Select>
          </div>
        </div>

        <div class="flex items-center space-x-2">
          <Switch :checked="probeEnabled" @update:checked="probeEnabled = $event" id="probe" />
          <Label for="probe">启用 Usage 用量探测</Label>
        </div>

        <div class="grid gap-4 md:grid-cols-3" v-if="probeEnabled">
          <div class="grid gap-2">
            <Label>最大探测账号数</Label>
            <Input type="number" v-model.number="maxProbe" :min="0" />
          </div>
          <div class="grid gap-2">
            <Label>探测并发</Label>
            <Input type="number" v-model.number="probeWorkers" :min="1" />
          </div>
          <div class="grid gap-2">
            <Label>补号并发</Label>
            <Input type="number" v-model.number="registerWorkers" :min="1" />
          </div>
        </div>

        <div class="space-y-3">
          <div class="flex items-center space-x-2">
            <Switch :checked="delete401" @update:checked="delete401 = $event" id="del401" />
            <Label for="del401">删除 401/403 失效账号</Label>
          </div>
          <div class="flex items-center space-x-2">
            <Switch :checked="autoReenable" @update:checked="autoReenable = $event" id="reen" />
            <Label for="reen">自动恢复限额账号</Label>
          </div>
        </div>

        <div class="flex gap-4">
          <Button @click="handleSave" :disabled="isSaving" class="w-fit">
            {{ isSaving ? '保存中...' : '保存配置' }}
          </Button>
          <Button variant="outline" :disabled="isSaving" class="w-fit" @click="reloadConfig">
            撤销更改
          </Button>
        </div>
      </CardContent>
    </Card>
  </div>
</template>
