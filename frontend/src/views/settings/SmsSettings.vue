<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import SecretInput from '@/components/app/SecretInput.vue'
import { Label } from '@/components/ui/label'
import { Input } from '@/components/ui/input'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Switch } from '@/components/ui/switch'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { RefreshCw } from 'lucide-vue-next'
import {
  getSmsBalance,
  getSmsCountries,
  getSmsPrices,
  getSmsServices,
} from '@/lib/api'
import { useConfigStore } from '@/store/config'
import { toast } from 'vue-sonner'

const configStore = useConfigStore()

type SmsProvider = 'herosms' | 'smsbower'
type ProviderConfig = {
  apiKey: string
  service: string
  country: number
  maxPrice: number
}

const smsProvider = ref<SmsProvider>('herosms')
const providerConfigs = ref<Record<SmsProvider, ProviderConfig>>({
  herosms: { apiKey: '', service: 'dr', country: 187, maxPrice: -1 },
  smsbower: { apiKey: '', service: 'dr', country: 187, maxPrice: -1 },
})

const apiKey = ref('')
const service = ref('dr')
const country = ref(187)
const maxPrice = ref(-1)
const reusePhone = ref(true)
const phoneExtraMax = ref(3)
const isSaving = ref(false)

const balance = ref<number | null>(null)
const isLoadingBalance = ref(false)
const services = ref<{ code: string; name: string }[]>([])
const serviceSearch = ref('')
const serviceDropdownOpen = ref(false)
const countries = ref<{ id: number; chn: string; eng: string }[]>([])
const countrySearch = ref('')
const countryDropdownOpen = ref(false)
const countryPrices = ref<Record<number, number>>({})
const isLoadingCountryPrices = ref(false)
const priceInfo = ref<{ price: number; count: number } | null>(null)
const isLoadingPrices = ref(false)

const providerLabelMap: Record<SmsProvider, string> = {
  herosms: 'HeroSMS',
  smsbower: 'SMS Bower',
}

const persistCurrentProviderFields = (provider: SmsProvider) => {
  providerConfigs.value[provider] = {
    apiKey: apiKey.value,
    service: service.value,
    country: country.value,
    maxPrice: maxPrice.value,
  }
}

const loadProviderFields = (provider: SmsProvider) => {
  const cfg = providerConfigs.value[provider]
  apiKey.value = cfg.apiKey
  service.value = cfg.service
  country.value = cfg.country
  maxPrice.value = cfg.maxPrice
}

const selectedProviderLabel = computed(() => providerLabelMap[smsProvider.value])

const selectedServiceLabel = computed(() => {
  const s = services.value.find((i) => i.code === service.value)
  return s ? `${s.code} - ${s.name}` : service.value
})

const countryLabel = (c: { id: number; chn: string; eng: string }) => {
  const price = countryPrices.value[c.id]
  const priceStr = price != null ? ` - min $${price}` : ''
  return `${c.chn} - ${c.eng}${priceStr}`
}

const selectedCountryLabel = computed(() => {
  const c = countries.value.find((i) => i.id === country.value)
  return c ? countryLabel(c) : String(country.value)
})

const filteredServices = computed(() => {
  const q = serviceSearch.value.toLowerCase()
  if (!q) return services.value
  return services.value.filter(
    (s) => s.code.toLowerCase().includes(q) || s.name.toLowerCase().includes(q),
  )
})

const filteredCountries = computed(() => {
  const q = countrySearch.value.toLowerCase()
  if (!q) return countries.value
  return countries.value.filter(
    (c) => c.chn.toLowerCase().includes(q) || c.eng.toLowerCase().includes(q) || String(c.id).includes(q),
  )
})

const applyConfig = (c: Record<string, any>) => {
  providerConfigs.value = {
    herosms: {
      apiKey: c.herosms_api_key || '',
      service: c.herosms_service || 'dr',
      country: c.herosms_country ?? 187,
      maxPrice: c.herosms_max_price ?? -1,
    },
    smsbower: {
      apiKey: c.smsbower_api_key || '',
      service: c.smsbower_service || 'dr',
      country: c.smsbower_country ?? 187,
      maxPrice: c.smsbower_max_price ?? -1,
    },
  }
  smsProvider.value = (c.sms_provider || 'herosms') as SmsProvider
  loadProviderFields(smsProvider.value)
  reusePhone.value = c.register_reuse_phone_to_max !== false
  phoneExtraMax.value = c.register_phone_extra_max ?? 3
}

const reloadConfig = async () => {
  const latestConfig = await configStore.fetchConfig()
  applyConfig(latestConfig)
}

const fetchBalance = async () => {
  if (!apiKey.value.trim()) {
    toast.warning('请先配置 API Key')
    return
  }
  isLoadingBalance.value = true
  try {
    const { data } = await getSmsBalance(smsProvider.value, apiKey.value.trim())
    balance.value = data.balance ?? null
  } catch (e: any) {
    balance.value = null
    toast.error(e.response?.data?.error || e.message || '获取余额失败')
  } finally {
    isLoadingBalance.value = false
  }
}

const fetchServices = async () => {
  try {
    const { data } = await getSmsServices(smsProvider.value)
    services.value = data.services || []
  } catch {
    services.value = []
  }
}

const fetchCountries = async () => {
  try {
    const { data } = await getSmsCountries(smsProvider.value)
    countries.value = data.countries || []
  } catch {
    countries.value = []
  }
}

const fetchPrices = async () => {
  if (!service.value || !country.value || !apiKey.value.trim()) {
    priceInfo.value = null
    return
  }
  isLoadingPrices.value = true
  try {
    const { data } = await getSmsPrices(smsProvider.value, service.value, country.value, apiKey.value.trim())
    const prices = data.prices || {}
    const countryKey = String(country.value)
    const serviceKey = service.value
    if (prices[countryKey] && prices[countryKey][serviceKey]) {
      const info = prices[countryKey][serviceKey]
      priceInfo.value = { price: info.cost, count: info.count }
    } else {
      priceInfo.value = null
      for (const cid of Object.keys(prices)) {
        const svc = prices[cid]
        if (svc[serviceKey]) {
          priceInfo.value = { price: svc[serviceKey].cost, count: svc[serviceKey].count }
          break
        }
      }
    }
  } catch {
    priceInfo.value = null
  } finally {
    isLoadingPrices.value = false
  }
}

const fetchCountryPrices = async () => {
  if (!service.value || !apiKey.value.trim()) {
    countryPrices.value = {}
    return
  }
  isLoadingCountryPrices.value = true
  try {
    const { data } = await getSmsPrices(smsProvider.value, service.value, undefined, apiKey.value.trim())
    const prices = data.prices || {}
    const map: Record<number, number> = {}
    for (const countryId of Object.keys(prices)) {
      const svcMap = prices[countryId]
      if (svcMap[service.value]) {
        map[Number(countryId)] = svcMap[service.value].cost
      }
    }
    countryPrices.value = map
  } catch {
    countryPrices.value = {}
  } finally {
    isLoadingCountryPrices.value = false
  }
}

watch(service, () => {
  persistCurrentProviderFields(smsProvider.value)
  fetchCountryPrices()
})

watch([service, country], () => {
  persistCurrentProviderFields(smsProvider.value)
  fetchPrices()
})

watch(smsProvider, async (next, prev) => {
  persistCurrentProviderFields(prev)
  loadProviderFields(next)
  balance.value = null
  priceInfo.value = null
  countryPrices.value = {}
  await fetchServices()
  await fetchCountries()
  if (apiKey.value.trim()) {
    fetchBalance()
    fetchPrices()
    fetchCountryPrices()
  }
})

const selectService = (code: string) => {
  service.value = code
  serviceDropdownOpen.value = false
  serviceSearch.value = ''
}

const selectCountry = (id: number) => {
  country.value = id
  countryDropdownOpen.value = false
  countrySearch.value = ''
}

const handleServiceFocus = () => {
  serviceDropdownOpen.value = true
  serviceSearch.value = ''
}

const handleServiceBlur = () => {
  setTimeout(() => { serviceDropdownOpen.value = false }, 150)
}

const handleCountryFocus = () => {
  countryDropdownOpen.value = true
  countrySearch.value = ''
}

const handleCountryBlur = () => {
  setTimeout(() => { countryDropdownOpen.value = false }, 150)
}

onMounted(async () => {
  await reloadConfig()
  await fetchServices()
  await fetchCountries()
  if (apiKey.value.trim()) {
    fetchBalance()
    fetchPrices()
    fetchCountryPrices()
  }
})

const save = async () => {
  isSaving.value = true
  persistCurrentProviderFields(smsProvider.value)
  try {
    const latestConfig = await configStore.savePartialConfig({
      sms_provider: smsProvider.value,
      herosms_api_key: providerConfigs.value.herosms.apiKey,
      herosms_service: providerConfigs.value.herosms.service,
      herosms_country: providerConfigs.value.herosms.country,
      herosms_max_price: providerConfigs.value.herosms.maxPrice,
      smsbower_api_key: providerConfigs.value.smsbower.apiKey,
      smsbower_service: providerConfigs.value.smsbower.service,
      smsbower_country: providerConfigs.value.smsbower.country,
      smsbower_max_price: providerConfigs.value.smsbower.maxPrice,
      register_reuse_phone_to_max: reusePhone.value,
      register_phone_extra_max: phoneExtraMax.value,
    })
    applyConfig(latestConfig)
    toast.success(`${selectedProviderLabel.value} 配置已保存`)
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
      <h2 class="text-2xl font-bold tracking-tight">手机验证 / 接码平台</h2>
      <p class="text-muted-foreground">
        配置 add-phone 阶段的短信平台，当前可在 HeroSMS 和 SMS Bower 之间切换。
      </p>
    </div>

    <Card>
      <CardHeader class="space-y-3">
        <CardTitle class="text-sm font-medium">当前平台</CardTitle>
        <Select v-model="smsProvider">
          <SelectTrigger class="max-w-xs">
            <SelectValue placeholder="选择短信平台" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="herosms">HeroSMS</SelectItem>
            <SelectItem value="smsbower">SMS Bower</SelectItem>
          </SelectContent>
        </Select>
      </CardHeader>
    </Card>

    <Card>
      <CardHeader class="flex flex-row items-center justify-between space-y-0 pb-2">
        <CardTitle class="text-sm font-medium">当前余额</CardTitle>
        <Button variant="ghost" size="icon" class="size-7" :disabled="isLoadingBalance" @click="fetchBalance">
          <RefreshCw class="h-4 w-4" :class="{ 'animate-spin': isLoadingBalance }" />
        </Button>
      </CardHeader>
      <CardContent>
        <div class="text-2xl font-bold">
          <template v-if="balance !== null">${{ balance.toFixed(3) }}</template>
          <template v-else>
            <span class="text-muted-foreground text-base">未获取</span>
          </template>
        </div>
      </CardContent>
    </Card>

    <div class="space-y-4">
      <div class="grid gap-2">
        <Label>API Key</Label>
        <SecretInput v-model="apiKey" autocomplete="off" :placeholder="`${selectedProviderLabel} API Key`" />
      </div>

      <div class="grid gap-2">
        <Label>服务选择</Label>
        <div class="relative">
          <Input
            :model-value="serviceDropdownOpen ? serviceSearch : selectedServiceLabel"
            @update:model-value="serviceSearch = $event"
            @focus="handleServiceFocus"
            @blur="handleServiceBlur"
            placeholder="搜索服务..."
          />
          <div
            v-if="serviceDropdownOpen"
            class="absolute z-50 mt-1 w-full rounded-md border bg-popover text-popover-foreground shadow-md"
          >
            <div class="max-h-60 overflow-y-auto">
              <div class="p-1">
                <div
                  v-for="s in filteredServices"
                  :key="s.code"
                  class="relative flex cursor-pointer select-none items-center rounded-sm px-2 py-1.5 text-sm outline-none hover:bg-accent hover:text-accent-foreground"
                  :class="{ 'bg-accent': s.code === service }"
                  @mousedown.prevent="selectService(s.code)"
                >
                  {{ s.code }} - {{ s.name }}
                </div>
                <div v-if="filteredServices.length === 0" class="px-2 py-1.5 text-sm text-muted-foreground">
                  无匹配结果
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="grid gap-2">
        <Label>地区选择</Label>
        <div class="relative">
          <Input
            :model-value="countryDropdownOpen ? countrySearch : selectedCountryLabel"
            @update:model-value="countrySearch = $event"
            @focus="handleCountryFocus"
            @blur="handleCountryBlur"
            placeholder="搜索地区..."
          />
          <div
            v-if="countryDropdownOpen"
            class="absolute z-50 mt-1 w-full rounded-md border bg-popover text-popover-foreground shadow-md"
          >
            <div class="max-h-60 overflow-y-auto">
              <div class="p-1">
                <div
                  v-for="c in filteredCountries"
                  :key="c.id"
                  class="relative flex cursor-pointer select-none items-center justify-between rounded-sm px-2 py-1.5 text-sm outline-none hover:bg-accent hover:text-accent-foreground"
                  :class="[
                    { 'bg-accent': c.id === country },
                    countryPrices[c.id] != null
                      ? (maxPrice > 0 && countryPrices[c.id] > maxPrice ? 'text-red-500' : 'text-green-600')
                      : (Object.keys(countryPrices).length > 0 ? 'text-muted-foreground' : ''),
                  ]"
                  @mousedown.prevent="selectCountry(c.id)"
                >
                  <span>{{ c.chn }} - {{ c.eng }}</span>
                  <span
                    v-if="countryPrices[c.id] != null"
                    class="ml-2 whitespace-nowrap text-xs font-medium"
                  >
                    min ${{ countryPrices[c.id] }}
                  </span>
                  <span
                    v-else-if="Object.keys(countryPrices).length > 0"
                    class="ml-2 whitespace-nowrap text-xs"
                  >
                    无号
                  </span>
                </div>
                <div v-if="filteredCountries.length === 0" class="px-2 py-1.5 text-sm text-muted-foreground">
                  无匹配结果
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <div class="grid gap-2">
        <Label>最高单价</Label>
        <Input
          v-model.number="maxPrice"
          type="number"
          placeholder="-1 表示不限制"
          :min="0"
          :step="0.01"
        />
        <p class="text-xs text-muted-foreground">在不超过该价格的范围内优先买号，`-1` 表示不限制。</p>
      </div>

      <div class="border rounded-md p-3 space-y-3">
        <div class="flex items-center justify-between gap-4">
          <div class="space-y-0.5">
            <Label for="reuse-phone">达到目标后复用号码继续注册</Label>
            <p class="text-xs text-muted-foreground">
              触发短信验证兜底后，如果号码仍在有效期内，允许继续复用以减少接码成本。
            </p>
          </div>
          <Switch :checked="reusePhone" @update:checked="reusePhone = $event" id="reuse-phone" />
        </div>
        <div v-if="reusePhone" class="grid gap-2 pt-2 border-t">
          <Label>额外注册上限</Label>
          <Input v-model.number="phoneExtraMax" type="number" :min="0" :step="1" />
          <p class="text-xs text-muted-foreground">
            号码还可用时，超过目标数后最多再跑多少个，默认 `3`。
          </p>
        </div>
      </div>

      <div v-if="priceInfo" class="border rounded-md p-3 text-sm">
        <p class="text-muted-foreground">当前价格信息</p>
        <p class="font-medium mt-1">
          单价: ${{ priceInfo.price }} / 可用数量: {{ priceInfo.count }}
        </p>
      </div>
      <div v-else-if="isLoadingPrices" class="border rounded-md p-3 text-sm">
        <p class="text-muted-foreground">正在获取价格信息...</p>
      </div>
    </div>

    <div class="flex gap-2">
      <Button variant="outline" @click="reloadConfig">撤销更改</Button>
      <Button @click="save" :disabled="isSaving">{{ isSaving ? '保存中...' : '保存配置' }}</Button>
    </div>
  </div>
</template>
