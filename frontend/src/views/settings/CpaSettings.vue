<script setup lang="ts">
import { ref, onMounted } from 'vue'
import SecretInput from '@/components/app/SecretInput.vue'
import { Label } from '@/components/ui/label'
import { Input } from '@/components/ui/input'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Switch } from '@/components/ui/switch'
import { Field, FieldLabel, FieldDescription } from '@/components/ui/field'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { getSyncStatus, getPoolStatus } from '@/lib/api'
import { formatBisyncSummary, runBisync } from '@/lib/bisync'
import { useConfigStore } from '@/store/config'
import { toast } from 'vue-sonner'

const configStore = useConfigStore()
const pushMode = ref('cpa')
const cpaUrl = ref('')
const cpaToken = ref('')
const autoSync = ref(false)
const useProxy = ref(false)
// Sub2Api
const sub2apiUrl = ref('')
const sub2apiEmail = ref('')
const sub2apiPassword = ref('')
const sub2apiGroupName = ref('codex')
const isSaving = ref(false)
const syncStatus = ref<any>(null)
const poolStatus = ref<any>(null)

const applyConfig = (c: Record<string, any>) => {
  pushMode.value = c.push_mode || 'cpa'
  cpaUrl.value = c.SUB2API_URL || ''
  cpaToken.value = c.SUB2API_TOKEN || ''
  autoSync.value = !!c.cpa_auto_sync
  useProxy.value = !!c.cpa_use_proxy
  sub2apiUrl.value = c.sub2api_url || ''
  sub2apiEmail.value = c.sub2api_email || ''
  sub2apiPassword.value = c.sub2api_password || ''
  sub2apiGroupName.value = c.sub2api_group_name || 'codex'
}

const reloadConfig = async () => {
  const latestConfig = await configStore.fetchConfig()
  applyConfig(latestConfig)
}

onMounted(async () => {
  await reloadConfig()

  try {
    const { data: sync } = await getSyncStatus()
    if (sync.ok) syncStatus.value = sync
  } catch { /* silent */ }

  try {
    const { data: pool } = await getPoolStatus()
    if (pool.ok) poolStatus.value = pool
  } catch { /* silent */ }
})

const save = async () => {
  isSaving.value = true
  try {
    const latestConfig = await configStore.savePartialConfig({
      push_mode: pushMode.value,
      SUB2API_URL: cpaUrl.value,
      SUB2API_TOKEN: cpaToken.value,
      cpa_auto_sync: autoSync.value,
      cpa_use_proxy: useProxy.value,
      sub2api_url: sub2apiUrl.value,
      sub2api_email: sub2apiEmail.value,
      sub2api_password: sub2apiPassword.value,
      sub2api_group_name: sub2apiGroupName.value,
    })
    applyConfig(latestConfig)
    toast.success('CPA 配置已保存')
  } catch (e: any) {
    toast.error(e.message)
  } finally {
    isSaving.value = false
  }
}

const bisyncing = ref(false)
const refreshStatus = async () => {
  try {
    const { data: sync } = await getSyncStatus()
    if (sync.ok) syncStatus.value = sync
  } catch { /* silent */ }
  try {
    const { data: pool } = await getPoolStatus()
    if (pool.ok) poolStatus.value = pool
  } catch { /* silent */ }
}
const handleBisync = async () => {
  if (bisyncing.value) return
  bisyncing.value = true
  const toastId = toast.loading('CPA 同步中...')
  try {
    const result = await runBisync()
    toast.dismiss(toastId)
    const summary = formatBisyncSummary(result)
    if (result.error) {
      toast.error(`同步失败：${result.error}`)
    } else if (!result.ok) {
      toast.warning(`同步完成但有失败 · ${summary}`)
    } else if (result.uploaded === 0 && result.downloaded === 0 && result.remote_deleted === 0) {
      toast.success('本地与远程一致，无需操作')
    } else {
      toast.success(`CPA 同步完成 · ${summary}`)
    }
    await refreshStatus()
  } catch (err: any) {
    toast.dismiss(toastId)
    toast.error(err.response?.data?.error || err.message || '同步失败')
  } finally {
    bisyncing.value = false
  }
}
</script>

<template>
  <div class="page-shell">
    <div>
      <h2 class="text-2xl font-bold tracking-tight">推送设置</h2>
      <p class="text-muted-foreground">管理注册完成后 OAuth Token 的推送方式。</p>
    </div>

    <!-- Push Mode Selector -->
    <Field class="max-w-xs">
      <FieldLabel>推送模式</FieldLabel>
      <Select v-model="pushMode">
        <SelectTrigger>
          <SelectValue placeholder="选择推送模式" />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value="cpa">CPA (文件上传)</SelectItem>
          <SelectItem value="sub2api">Sub2Api (API 创建账号)</SelectItem>
          <SelectItem value="both">CPA + Sub2Api (双推)</SelectItem>
          <SelectItem value="none">关闭推送</SelectItem>
        </SelectContent>
      </Select>
      <FieldDescription>CPA: 通过 auth-files 上传 Token 文件 / Sub2Api: 通过 API 登录并直接创建账号</FieldDescription>
    </Field>

    <!-- Sync Status -->
    <div class="flex gap-4 flex-wrap" v-if="(syncStatus || poolStatus) && (pushMode === 'cpa' || pushMode === 'both')">
      <div class="border rounded-md p-3 text-sm" v-if="poolStatus">
        <p class="text-muted-foreground">Token 文件</p>
        <p class="font-medium mt-1">本地: {{ poolStatus.local }} / 远程: {{ poolStatus.remote }}</p>
      </div>
      <div class="border rounded-md p-3 text-sm" v-if="syncStatus">
        <p class="text-muted-foreground">同步状态</p>
        <p class="font-medium mt-1">
          待推: {{ syncStatus.summary?.pending_upload ?? syncStatus.pending_upload ?? 0 }} /
          仅远程: {{ syncStatus.summary?.remote_only ?? syncStatus.remote_only ?? 0 }} /
          远程已删: {{ syncStatus.summary?.remote_deleted ?? syncStatus.remote_deleted ?? 0 }} /
          已同步: {{ syncStatus.summary?.synced ?? syncStatus.synced ?? 0 }}
        </p>
      </div>
    </div>

    <!-- CPA Config -->
    <div class="space-y-4" v-if="pushMode === 'cpa' || pushMode === 'both'">
      <h3 class="text-lg font-semibold mt-2">CPA 配置</h3>
      <div class="grid gap-2">
        <Label>CPA (Sub2API) URL</Label>
        <Input v-model="cpaUrl" placeholder="https://your-sub2api.example.com" />
      </div>
      <div class="grid gap-2">
        <Label>API Token</Label>
        <SecretInput v-model="cpaToken" autocomplete="off" placeholder="Bearer Token" />
      </div>
      <div class="flex items-center space-x-2">
        <Switch :checked="autoSync" @update:checked="autoSync = $event" id="auto-sync" />
        <Label for="auto-sync">注册完成后自动同步</Label>
      </div>
      <div class="flex items-center space-x-2">
        <Switch :checked="useProxy" @update:checked="useProxy = $event" id="use-proxy" />
        <div>
          <Label for="use-proxy">使用代理推送</Label>
          <p class="text-xs text-muted-foreground mt-0.5">开启后将使用「网络代理」设置中配置的代理进行 CPA 推送与拉取</p>
        </div>
      </div>
    </div>

    <!-- Sub2Api Config -->
    <div class="space-y-4" v-if="pushMode === 'sub2api' || pushMode === 'both'">
      <h3 class="text-lg font-semibold mt-2">Sub2Api 配置</h3>
      <div class="grid gap-2">
        <Label>Sub2Api URL</Label>
        <Input v-model="sub2apiUrl" placeholder="https://sub2api.example.com" />
        <p class="text-xs text-muted-foreground">Sub2Api 后台地址，用于通过 API 直接创建账号</p>
      </div>
      <div class="grid gap-2">
        <Label>登录邮箱</Label>
        <Input v-model="sub2apiEmail" placeholder="admin@example.com" />
      </div>
      <div class="grid gap-2">
        <Label>登录密码</Label>
        <SecretInput v-model="sub2apiPassword" autocomplete="off" placeholder="Sub2Api 登录密码" />
      </div>
      <div class="grid gap-2">
        <Label>目标分组名称</Label>
        <Input v-model="sub2apiGroupName" placeholder="codex" />
        <p class="text-xs text-muted-foreground">账号将被添加到此分组，需在 Sub2Api 后台预先创建</p>
      </div>
    </div>

    <div class="flex gap-2">
      <Button variant="outline" @click="reloadConfig">撤销更改</Button>
      <Button @click="save" :disabled="isSaving">{{ isSaving ? '保存中...' : '保存配置' }}</Button>
      <Button v-if="pushMode === 'cpa' || pushMode === 'both'" variant="secondary" :disabled="bisyncing" @click="handleBisync">{{ bisyncing ? '同步中...' : '立即同步' }}</Button>
    </div>
  </div>
</template>

