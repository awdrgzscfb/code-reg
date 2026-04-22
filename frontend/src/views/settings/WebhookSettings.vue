<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import SecretInput from '@/components/app/SecretInput.vue'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Switch } from '@/components/ui/switch'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'
import { testWebhook } from '@/lib/api'
import { useConfigStore } from '@/store/config'
import { toast } from 'vue-sonner'

type PlatformKey = 'telegram' | 'dingtalk' | 'wxwork'

const configStore = useConfigStore()

const enabled = ref(false)
const selectedPlatforms = ref<PlatformKey[]>([])
const configTab = ref<PlatformKey>('telegram')
const tgToken = ref('')
const tgChatId = ref('')
const dingUrl = ref('')
const dingSecret = ref('')
const wxUrl = ref('')
const isSaving = ref(false)
const isTesting = ref(false)

const applyConfig = (config: Record<string, any>) => {
  enabled.value = Boolean(config.webhook_enabled)

  if (Array.isArray(config.webhook_type)) {
    selectedPlatforms.value = config.webhook_type.filter(Boolean)
  } else if (typeof config.webhook_type === 'string' && config.webhook_type) {
    selectedPlatforms.value = [config.webhook_type]
  } else {
    selectedPlatforms.value = []
  }

  tgToken.value = config.webhook_tg_token || ''
  tgChatId.value = config.webhook_tg_chat_id || ''
  dingUrl.value = config.webhook_ding_url || ''
  dingSecret.value = config.webhook_ding_secret || ''
  wxUrl.value = config.webhook_wxwork_url || ''
}

const reloadConfig = async () => {
  await configStore.fetchConfig()
  applyConfig(configStore.config)
}

const isTgConfigured = computed(() => Boolean(tgToken.value.trim() && tgChatId.value.trim()))
const isDingConfigured = computed(() => Boolean(dingUrl.value.trim()))
const isWxConfigured = computed(() => Boolean(wxUrl.value.trim()))

const platformOptions = computed(() => [
  { key: 'telegram' as const, label: 'Telegram', configured: isTgConfigured.value },
  { key: 'dingtalk' as const, label: '钉钉', configured: isDingConfigured.value },
  { key: 'wxwork' as const, label: '企业微信', configured: isWxConfigured.value },
])

const validSelectedPlatforms = computed(() => selectedPlatforms.value.filter((platform) => {
  if (platform === 'telegram') return isTgConfigured.value
  if (platform === 'dingtalk') return isDingConfigured.value
  if (platform === 'wxwork') return isWxConfigured.value
  return false
}))

const handleTogglePlatform = (platform: PlatformKey, checked: boolean) => {
  const option = platformOptions.value.find((item) => item.key === platform)
  if (!option?.configured) return

  if (checked) {
    if (!selectedPlatforms.value.includes(platform)) {
      selectedPlatforms.value.push(platform)
    }
    return
  }

  selectedPlatforms.value = selectedPlatforms.value.filter((item) => item !== platform)
}

const handleSave = async () => {
  isSaving.value = true
  try {
    const latestConfig = await configStore.savePartialConfig({
      webhook_enabled: enabled.value,
      webhook_type: validSelectedPlatforms.value,
      webhook_tg_token: tgToken.value,
      webhook_tg_chat_id: tgChatId.value,
      webhook_ding_url: dingUrl.value,
      webhook_ding_secret: dingSecret.value,
      webhook_wxwork_url: wxUrl.value,
    })

    applyConfig(latestConfig)
    toast.success('Webhook 配置已保存')
  } catch (error: any) {
    toast.error(error.message || '保存配置失败')
  } finally {
    isSaving.value = false
  }
}

const handleTest = async () => {
  isTesting.value = true
  try {
    const { data } = await testWebhook({
      webhook_enabled: true,
      webhook_type: validSelectedPlatforms.value,
      webhook_tg_token: tgToken.value,
      webhook_tg_chat_id: tgChatId.value,
      webhook_ding_url: dingUrl.value,
      webhook_ding_secret: dingSecret.value,
      webhook_wxwork_url: wxUrl.value,
    }, true)

    if (data.ok) {
      toast.success(data.detail || '测试通知已发送')
    } else {
      toast.error(data.error || '发送失败')
    }
  } catch (error: any) {
    toast.error(error.response?.data?.error || '测试请求失败')
  } finally {
    isTesting.value = false
  }
}

onMounted(reloadConfig)
</script>

<template>
  <div class="page-shell">
    <div class="flex flex-wrap items-center justify-between gap-4">
      <div>
        <h2 class="text-2xl font-bold tracking-tight">Webhook 通知</h2>
        <p class="text-sm text-muted-foreground mt-2">
          配置 Telegram、钉钉和企业微信通知。先填写平台参数，再决定哪些参与推送。
        </p>
      </div>
      <div class="flex items-center gap-3 flex-shrink-0">
        <Label for="webhook-enable" class="text-sm font-medium">启用通知提醒</Label>
        <Switch id="webhook-enable" :checked="enabled" @update:checked="enabled = $event" />
      </div>
    </div>
        <div v-if="enabled" class="space-y-6">
          <Tabs v-model="configTab">
            <TabsList class="grid w-full max-w-md grid-cols-3">
              <TabsTrigger value="telegram">
                Telegram
                <span v-if="isTgConfigured" class="ml-1.5 inline-block h-2 w-2 rounded-full bg-emerald-500" />
              </TabsTrigger>
              <TabsTrigger value="dingtalk">
                钉钉
                <span v-if="isDingConfigured" class="ml-1.5 inline-block h-2 w-2 rounded-full bg-emerald-500" />
              </TabsTrigger>
              <TabsTrigger value="wxwork">
                企业微信
                <span v-if="isWxConfigured" class="ml-1.5 inline-block h-2 w-2 rounded-full bg-emerald-500" />
              </TabsTrigger>
            </TabsList>

            <TabsContent value="telegram" class="mt-4 space-y-4">
              <div class="grid gap-2">
                <Label>Bot Token</Label>
                <SecretInput v-model="tgToken" autocomplete="off" placeholder="123456:ABC-DEF..." />
              </div>
              <div class="grid gap-2">
                <Label>Chat ID</Label>
                <Input v-model="tgChatId" placeholder="-100xxxxxxxxxx" />
              </div>
            </TabsContent>

            <TabsContent value="dingtalk" class="mt-4 space-y-4">
              <div class="grid gap-2">
                <Label>Webhook URL</Label>
                <TooltipProvider>
                  <Tooltip>
                    <TooltipTrigger as-child>
                      <Input
                        v-model="dingUrl"
                        placeholder="https://oapi.dingtalk.com/robot/send?access_token=..."
                        class="truncate"
                      />
                    </TooltipTrigger>
                    <TooltipContent v-if="dingUrl" side="bottom" class="max-w-md break-all">
                      {{ dingUrl }}
                    </TooltipContent>
                  </Tooltip>
                </TooltipProvider>
              </div>
              <div class="grid gap-2">
                <Label>加签密钥（可选）</Label>
                <SecretInput v-model="dingSecret" autocomplete="off" placeholder="SEC..." />
              </div>
            </TabsContent>

            <TabsContent value="wxwork" class="mt-4 space-y-4">
              <div class="grid gap-2">
                <Label>Webhook URL</Label>
                <TooltipProvider>
                  <Tooltip>
                    <TooltipTrigger as-child>
                      <Input
                        v-model="wxUrl"
                        placeholder="https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=..."
                        class="truncate"
                      />
                    </TooltipTrigger>
                    <TooltipContent v-if="wxUrl" side="bottom" class="max-w-md break-all">
                      {{ wxUrl }}
                    </TooltipContent>
                  </Tooltip>
                </TooltipProvider>
              </div>
            </TabsContent>
          </Tabs>

          <div class="space-y-3 rounded-lg border p-4">
            <div class="space-y-1">
              <Label>推送平台</Label>
              <p class="text-sm text-muted-foreground">全部平台都会显示，未完成配置的平台保持禁用状态。</p>
            </div>
            <div class="grid gap-3 md:grid-cols-3">
              <label
                v-for="platform in platformOptions"
                :key="platform.key"
                :for="`push-${platform.key}`"
                class="flex cursor-pointer items-center justify-between rounded-md border px-4 py-3 hover:bg-muted/50 transition-colors"
                :class="{ 'cursor-not-allowed opacity-50': !platform.configured }"
              >
                <div class="flex items-center gap-3">
                  <Checkbox
                    :id="`push-${platform.key}`"
                    :checked="selectedPlatforms.includes(platform.key)"
                    :disabled="!platform.configured"
                    @update:checked="(value) => handleTogglePlatform(platform.key, Boolean(value))"
                  />
                  <span class="text-sm font-medium">{{ platform.label }}</span>
                </div>
                <Badge :variant="platform.configured ? 'success' : 'secondary'" class="text-xs">
                  {{ platform.configured ? '已配置' : '未配置' }}
                </Badge>
              </label>
            </div>
          </div>
        </div>

        <div v-else class="rounded-lg border border-dashed px-4 py-5 text-sm text-muted-foreground">
          关闭状态下不会发送任何 Webhook 通知，仍然可以先把平台参数配置好。
        </div>

        <div class="flex flex-wrap gap-2">
          <Button variant="outline" @click="reloadConfig">撤销更改</Button>
          <Button :disabled="isSaving" @click="handleSave">
            {{ isSaving ? '保存中...' : '保存配置' }}
          </Button>
          <Button variant="secondary" :disabled="isTesting || validSelectedPlatforms.length === 0" @click="handleTest">
            {{ isTesting ? '测试中...' : '发送测试消息' }}
          </Button>
        </div>
  </div>
</template>

