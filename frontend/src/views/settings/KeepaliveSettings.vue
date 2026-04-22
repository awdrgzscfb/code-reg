<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { Label } from '@/components/ui/label'
import { Input } from '@/components/ui/input'
import { Button } from '@/components/ui/button'
import { Switch } from '@/components/ui/switch'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { useConfigStore } from '@/store/config'
import { toast } from 'vue-sonner'

const configStore = useConfigStore()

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
  await reloadConfig()
})

const save = async () => {
  isSaving.value = true
  try {
    const nextProbeEnabled = probeEnabled.value
    const latestConfig = await configStore.savePartialConfig({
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
    toast.success('保活参数已保存')
  } catch (e: any) {
    toast.error(e.message)
  } finally {
    isSaving.value = false
  }
}
</script>

<template>
  <div class="page-shell">
    <div>
      <h2 class="text-2xl font-bold tracking-tight">保活参数配置</h2>
      <p class="text-muted-foreground">管理保活间隔、目标数量、探测参数等核心配置。</p>
    </div>

    <div class="space-y-6">
      <div class="grid gap-4 md:grid-cols-3 items-end">
        <div class="grid gap-2">
          <Label>保活间隔（秒）</Label>
          <Input type="number" v-model.number="interval" :min="300" />
          <p class="text-xs text-muted-foreground">最小 300 秒</p>
        </div>
        <div class="grid gap-2">
          <Label>目标账号数量</Label>
          <Input type="number" v-model.number="targetCount" :min="0" />
          <p class="text-xs text-muted-foreground">低于此数自动补号</p>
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
          <p class="text-xs text-muted-foreground">限额账号处理方式</p>
        </div>
      </div>

      <div class="flex items-center space-x-2">
        <Switch :checked="probeEnabled" @update:checked="probeEnabled = $event" id="probe-cfg" />
        <Label for="probe-cfg">启用 Usage 用量探测</Label>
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
          <Switch :checked="delete401" @update:checked="delete401 = $event" id="del401-cfg" />
          <Label for="del401-cfg">自动删除 401/403 失效账号</Label>
        </div>
        <div class="flex items-center space-x-2">
          <Switch :checked="autoReenable" @update:checked="autoReenable = $event" id="reen-cfg" />
          <Label for="reen-cfg">自动恢复限额账号</Label>
        </div>
      </div>
    </div>

    <div class="flex gap-2">
      <Button variant="outline" @click="reloadConfig">撤销更改</Button>
      <Button @click="save" :disabled="isSaving">{{ isSaving ? '保存中...' : '保存配置' }}</Button>
    </div>
  </div>
</template>
