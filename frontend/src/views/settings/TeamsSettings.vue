<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { Plus, Trash2 } from 'lucide-vue-next'
import SecretInput from '@/components/app/SecretInput.vue'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Label } from '@/components/ui/label'
import { Input } from '@/components/ui/input'
import { Button } from '@/components/ui/button'
import { useConfigStore } from '@/store/config'
import { toast } from 'vue-sonner'

interface TeamItem {
  name: string
  account_id: string
  auth_token: string
  session_token: string
  max_invites: number
}

const configStore = useConfigStore()
const teams = ref<TeamItem[]>([])
const isSaving = ref(false)
const hasLoaded = ref(false)

const createEmptyTeam = (): TeamItem => ({
  name: '',
  account_id: '',
  auth_token: '',
  session_token: '',
  max_invites: 4,
})

const normalizeTeam = (team: Record<string, any> = {}): TeamItem => ({
  name: team.name || '',
  account_id: team.account_id || '',
  auth_token: team.auth_token || '',
  session_token: team.session_token || '',
  max_invites: Number.isFinite(Number(team.max_invites)) && Number(team.max_invites) > 0
    ? Number(team.max_invites)
    : 4,
})

const applyConfig = (config: Record<string, any>) => {
  if (Array.isArray(config.teams) && config.teams.length > 0) {
    teams.value = config.teams.map((team: Record<string, any>) => normalizeTeam(team))
    return
  }

  if (config.team_auth_token || config.team_session_token) {
    teams.value = [normalizeTeam({
      name: config.team_name || '',
      account_id: config.team_account_id || '',
      auth_token: config.team_auth_token || '',
      session_token: config.team_session_token || '',
      max_invites: config.team_max_invites,
    })]
    return
  }

  teams.value = []
}

const reloadConfig = async () => {
  const latestConfig = await configStore.fetchConfig()
  applyConfig(latestConfig)
  hasLoaded.value = true
}

onMounted(reloadConfig)

const addTeam = () => {
  teams.value.push(createEmptyTeam())
}

const removeTeam = (index: number) => {
  teams.value.splice(index, 1)
  toast.info('Team 已从当前页面移除，点击保存配置后会真正写入 config.json')
}

const save = async () => {
  isSaving.value = true
  try {
    const normalizedTeams = teams.value.map((team) => normalizeTeam(team))
    const latestConfig = await configStore.savePartialConfig({
      teams: normalizedTeams,
      team_auth_token: normalizedTeams[0]?.auth_token || '',
      team_session_token: normalizedTeams[0]?.session_token || '',
    })
    applyConfig(latestConfig)
    toast.success('Team 配置已保存')
  } catch (error: any) {
    toast.error(error.message)
  } finally {
    isSaving.value = false
  }
}
</script>

<template>
  <div class="page-shell">
    <div class="flex items-center justify-between gap-4">
      <div>
        <h2 class="text-2xl font-bold tracking-tight">Team 管理</h2>
        <p class="text-muted-foreground">配置 Team 名称、Workspace ID、邀请上限以及邀请凭据。</p>
      </div>
      <Button @click="addTeam" size="sm" class="gap-1.5">
        <Plus class="h-4 w-4" /> 添加 Team
      </Button>
    </div>

    <div v-if="hasLoaded && teams.length === 0" class="border rounded-lg p-8 text-center text-muted-foreground">
      当前没有 Team 配置。请点击右上角继续添加；需要删除Team，也记得点击下方“保存配置”。
    </div>

    <div class="flex flex-col gap-4">
      <Card v-for="(team, index) in teams" :key="index">
        <CardHeader class="flex flex-row items-start justify-between gap-4">
          <div class="grid gap-1">
            <CardTitle>Team #{{ index + 1 }}</CardTitle>
            <CardDescription>这些字段会直接写入 `config.json` 并用于 Team 邀请流程。</CardDescription>
          </div>
          <Button
            variant="ghost"
            size="icon"
            @click="removeTeam(index)"
            class="shrink-0 text-destructive hover:text-destructive"
          >
            <Trash2 class="h-4 w-4" />
          </Button>
        </CardHeader>
        <CardContent class="grid gap-4 md:grid-cols-2">
          <div class="grid gap-2">
            <Label>Team 名称</Label>
            <Input v-model="team.name" placeholder="My Workspace" />
          </div>
          <div class="grid gap-2">
            <Label>Workspace / Account ID</Label>
            <Input v-model="team.account_id" placeholder="d73d36e2-977d-45db-8022-..." />
          </div>
          <div class="grid gap-2">
            <Label>最大邀请数</Label>
            <Input type="number" v-model.number="team.max_invites" :min="1" />
          </div>
          <div class="grid gap-2">
            <Label>Auth Token</Label>
            <SecretInput v-model="team.auth_token" autocomplete="off" placeholder="Bearer xxx..." />
          </div>
          <div class="grid gap-2 md:col-span-2">
            <Label>Session Token</Label>
            <SecretInput v-model="team.session_token" autocomplete="off" placeholder="sess-xxx..." />
          </div>
        </CardContent>
      </Card>
    </div>

    <div v-if="hasLoaded" class="flex gap-2">
      <Button variant="outline" @click="reloadConfig">撤销更改</Button>
      <Button @click="save" :disabled="isSaving">{{ isSaving ? '保存中...' : '保存配置' }}</Button>
    </div>
  </div>
</template>

