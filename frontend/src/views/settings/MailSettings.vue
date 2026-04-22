<script setup lang="ts">
import { ref, onMounted } from 'vue'
import SecretInput from '@/components/app/SecretInput.vue'
import { Label } from '@/components/ui/label'
import { Input } from '@/components/ui/input'
import { Button } from '@/components/ui/button'
import { Tabs, TabsList, TabsTrigger, TabsContent } from '@/components/ui/tabs'
import { Field, FieldLabel, FieldDescription } from '@/components/ui/field'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { useConfigStore } from '@/store/config'
import { toast } from 'vue-sonner'

const configStore = useConfigStore()

const provider = ref('duckmail')
const duckApi = ref('')
const duckDomain = ref('')
const duckBearer = ref('')
const cfApi = ref('')
const cfDomain = ref('')
const cfPassword = ref('')
const yydsApi = ref('')
const yydsDomain = ref('')
const yydsDomains = ref('')
const yydsApiKey = ref('')
const ddgToken = ref('')
const ddgMailUrl = ref('')
// Hotmail
const hotmailAccounts = ref('')
const hotmailServiceMode = ref('remote')
const hotmailMailApiUrl = ref('')
const hotmailLocalApiUrl = ref('')
const isSaving = ref(false)

const applyConfig = (c: Record<string, any>) => {
  provider.value = c.mail_provider || 'duckmail'
  duckApi.value = c.duckmail_api_base || ''
  duckDomain.value = c.duckmail_domain || ''
  duckBearer.value = c.duckmail_bearer || ''
  cfApi.value = c.cf_mail_api_base || ''
  cfDomain.value = c.cf_mail_domain || ''
  cfPassword.value = c.cf_mail_admin_password || ''
  yydsApi.value = c.yyds_mail_api_base || ''
  yydsDomain.value = c.yyds_mail_domain || ''
  yydsApiKey.value = c.yyds_mail_api_key || ''
  const domains = c.yyds_mail_domains
  yydsDomains.value = Array.isArray(domains) ? domains.join(', ') : ''
  ddgToken.value = c.ddg_token || ''
  ddgMailUrl.value = c.ddg_mail_url || ''
  // Hotmail
  const accounts = c.hotmail_accounts
  hotmailAccounts.value = Array.isArray(accounts) && accounts.length > 0 ? JSON.stringify(accounts, null, 2) : ''
  hotmailServiceMode.value = c.hotmail_service_mode || 'remote'
  hotmailMailApiUrl.value = c.hotmail_mail_api_url || ''
  hotmailLocalApiUrl.value = c.hotmail_local_api_url || ''
}

const reloadConfig = async () => {
  const latestConfig = await configStore.fetchConfig()
  applyConfig(latestConfig)
}

onMounted(async () => {
  await reloadConfig()
})

const save = async () => {
  isSaving.value = true
  try {
    // 将逗号分隔的域名字符串转为列表
    const domainsList = yydsDomains.value
      .split(/[,，]/)
      .map((d: string) => d.trim())
      .filter((d: string) => d.length > 0)

    // 解析 Hotmail 账号池 JSON
    let parsedHotmailAccounts: any[] = []
    if (hotmailAccounts.value.trim()) {
      try {
        parsedHotmailAccounts = JSON.parse(hotmailAccounts.value.trim())
        if (!Array.isArray(parsedHotmailAccounts)) {
          toast.error('Hotmail 账号池格式错误，需要 JSON 数组')
          isSaving.value = false
          return
        }
      } catch {
        toast.error('Hotmail 账号池 JSON 格式错误')
        isSaving.value = false
        return
      }
    }

    const latestConfig = await configStore.savePartialConfig({
      mail_provider: provider.value,
      duckmail_api_base: duckApi.value,
      duckmail_domain: duckDomain.value,
      duckmail_bearer: duckBearer.value,
      cf_mail_api_base: cfApi.value,
      cf_mail_domain: cfDomain.value,
      cf_mail_admin_password: cfPassword.value,
      yyds_mail_api_base: yydsApi.value,
      yyds_mail_domain: yydsDomain.value,
      yyds_mail_api_key: yydsApiKey.value,
      yyds_mail_domains: domainsList,
      ddg_token: ddgToken.value,
      ddg_mail_url: ddgMailUrl.value,
      hotmail_accounts: parsedHotmailAccounts,
      hotmail_service_mode: hotmailServiceMode.value,
      hotmail_mail_api_url: hotmailMailApiUrl.value,
      hotmail_local_api_url: hotmailLocalApiUrl.value,
    })
    applyConfig(latestConfig)
    toast.success('邮箱配置已保存')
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
      <h2 class="text-2xl font-bold tracking-tight">邮箱设置</h2>
      <p class="text-muted-foreground">选择并配置您的临时邮件提供商。</p>
    </div>

    <Tabs v-model="provider">
      <TabsList class="grid w-full grid-cols-5 max-w-2xl mb-6">
        <TabsTrigger value="duckmail">DuckMail</TabsTrigger>
        <TabsTrigger value="cloudflare">CloudflareMail</TabsTrigger>
        <TabsTrigger value="yyds_mail">YYDS Mail</TabsTrigger>
        <TabsTrigger value="hotmail">Hotmail</TabsTrigger>
        <TabsTrigger value="ddg">DDG Email</TabsTrigger>
      </TabsList>
      <TabsContent value="duckmail" class="space-y-4">
        <div class="grid gap-2">
          <Label>Worker API Base</Label>
          <Input v-model="duckApi" placeholder="https://your-worker.xxxxx.workers.dev/api" />
        </div>
        <div class="grid gap-2">
          <Label>邮箱域名</Label>
          <Input v-model="duckDomain" placeholder="duckmail.sbs" />
        </div>
        <div class="grid gap-2">
          <Label>Admin 密码 / Bearer</Label>
          <SecretInput v-model="duckBearer" autocomplete="off" placeholder="your_admin_password" />
        </div>
      </TabsContent>
      <TabsContent value="cloudflare" class="space-y-4">
        <div class="grid gap-2">
          <Label>CF Mail API Base</Label>
          <Input v-model="cfApi" placeholder="https://your-worker.xxxxx.workers.dev/api" />
        </div>
        <div class="grid gap-2">
          <Label>CF 邮箱域名</Label>
          <Input v-model="cfDomain" placeholder="example.com 或多个域名用逗号分隔" />
        </div>
        <div class="grid gap-2">
          <Label>Admin 密码</Label>
          <SecretInput v-model="cfPassword" autocomplete="off" placeholder="admin_password" />
        </div>
      </TabsContent>
      <TabsContent value="yyds_mail" class="space-y-4">
        <div class="grid gap-2">
          <Label>API Base</Label>
          <Input v-model="yydsApi" placeholder="https://maliapi.215.im/v1" />
        </div>
        <div class="grid gap-2">
          <Label>API Key</Label>
          <SecretInput v-model="yydsApiKey" autocomplete="off" placeholder="your_api_key" />
        </div>
        <div class="grid gap-2">
          <Label>默认域名</Label>
          <Input v-model="yydsDomain" placeholder="example.com" />
          <p class="text-xs text-muted-foreground">单域名兜底，当域名池为空时使用</p>
        </div>
        <div class="grid gap-2">
          <Label>域名池 (多域名轮询)</Label>
          <Input v-model="yydsDomains" placeholder="a.com, b.com, c.com" />
          <p class="text-xs text-muted-foreground">多个域名用逗号分隔，注册时随机选择，为空则使用默认域名</p>
        </div>
      </TabsContent>
      <TabsContent value="hotmail" class="space-y-4">
        <Field>
          <FieldLabel>服务模式</FieldLabel>
          <Select v-model="hotmailServiceMode">
            <SelectTrigger>
              <SelectValue placeholder="选择服务模式" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="remote">Remote (远程 API)</SelectItem>
              <SelectItem value="local">Local (本地 Helper)</SelectItem>
            </SelectContent>
          </Select>
          <FieldDescription>Remote: 通过远程 API 读取邮件 / Local: 通过本地 hotmail_helper 服务</FieldDescription>
        </Field>
        <div class="grid gap-2" v-if="hotmailServiceMode === 'remote'">
          <Label>Remote Mail API URL</Label>
          <Input v-model="hotmailMailApiUrl" placeholder="https://apple.882263.xyz/api/mail-new" />
        </div>
        <div class="grid gap-2" v-if="hotmailServiceMode === 'local'">
          <Label>Local Helper URL</Label>
          <Input v-model="hotmailLocalApiUrl" placeholder="http://127.0.0.1:17373" />
        </div>
        <div class="grid gap-2">
          <Label>账号池 (JSON)</Label>
          <textarea v-model="hotmailAccounts" rows="8" placeholder='[
  {
    "email": "user@hotmail.com",
    "clientId": "your-microsoft-app-client-id",
    "refreshToken": "your-refresh-token"
  }
]' class="flex w-full rounded-md border border-input bg-transparent px-3 py-2 text-sm shadow-sm font-mono resize-y min-h-[120px]" />
          <p class="text-xs text-muted-foreground">每个账号需包含 email, clientId, refreshToken 字段。支持多个账号轮询使用。</p>
        </div>
      </TabsContent>
      <TabsContent value="ddg" class="space-y-4">
        <div class="grid gap-2">
          <Label>DuckDuckGo Token</Label>
          <SecretInput v-model="ddgToken" autocomplete="off" placeholder="kxxxxx..." />
          <p class="text-xs text-muted-foreground">DuckDuckGo Email Protection 的 Bearer Token，用于生成 @duck.com 别名</p>
        </div>
        <div class="grid gap-2">
          <Label>收件箱 API 地址</Label>
          <Input v-model="ddgMailUrl" placeholder="https://your-inbox-api.example.com" />
          <p class="text-xs text-muted-foreground">自建的收件箱查看服务 API 地址，需提供 /api/mails 和 /api/mails/:id 接口或者jwt来读取转发到的邮件
          </p>
        </div>
      </TabsContent>
    </Tabs>

    <div class="flex gap-2">
      <Button variant="outline" @click="reloadConfig">撤销更改</Button>
      <Button @click="save" :disabled="isSaving">{{ isSaving ? '保存中...' : '保存配置' }}</Button>
    </div>
  </div>
</template>
