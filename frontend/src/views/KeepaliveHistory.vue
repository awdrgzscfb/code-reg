<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { Trash2 } from 'lucide-vue-next'
import TablePagination from '@/components/app/TablePagination.vue'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { deleteKeepaliveHistory, getKeepaliveHistory } from '@/lib/api'
import { toast } from 'vue-sonner'

const formatDateTime = (value?: string) => {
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

type KeepaliveRecord = {
  _idx: number
  timestamp?: string
  total_checked?: number
  alive?: number
  dead_401?: number
  quota_limited?: number
  disabled?: number
  disabled_total?: number
  reenabled?: number
  registered?: number
}

const items = ref<KeepaliveRecord[]>([])
const loading = ref(true)
const selectedIds = ref<Set<number>>(new Set())
const currentPage = ref(1)
const pageSize = ref(20)

const loadHistory = async () => {
  loading.value = true
  try {
    const { data } = await getKeepaliveHistory()
    items.value = (data.items || []).map((item: KeepaliveRecord, index: number) => ({ ...item, _idx: index }))
  } catch {
    toast.error('加载保活记录失败')
  } finally {
    loading.value = false
  }
}

const totalPages = computed(() => Math.max(1, Math.ceil(items.value.length / pageSize.value)))

const pagedItems = computed(() => {
  const start = (currentPage.value - 1) * pageSize.value
  return items.value.slice(start, start + pageSize.value)
})

const currentPageIds = computed(() => pagedItems.value.map((item) => item._idx))
const allPageSelected = computed(() => currentPageIds.value.length > 0 && currentPageIds.value.every((id) => selectedIds.value.has(id)))
const somePageSelected = computed(() => currentPageIds.value.some((id) => selectedIds.value.has(id)))

const headerCheckedState = computed(() => {
  if (allPageSelected.value) return true
  if (somePageSelected.value) return 'indeterminate'
  return false
})

const toggleSelect = (index: number, checked: boolean) => {
  if (checked) {
    selectedIds.value.add(index)
  } else {
    selectedIds.value.delete(index)
  }
}

const toggleAllCurrentPage = (checked: boolean) => {
  currentPageIds.value.forEach((id) => {
    if (checked) {
      selectedIds.value.add(id)
    } else {
      selectedIds.value.delete(id)
    }
  })
}

const handleDelete = async (mode: 'all' | 'selected') => {
  try {
    const indices = mode === 'selected' ? Array.from(selectedIds.value) : []
    await deleteKeepaliveHistory(mode, indices)
    selectedIds.value.clear()
    toast.success(mode === 'all' ? '全部记录已清空' : '选中记录已删除')
    await loadHistory()
  } catch {
    toast.error('删除失败')
  }
}

watch(totalPages, (nextTotalPages) => {
  currentPage.value = Math.min(currentPage.value, nextTotalPages)
})

onMounted(loadHistory)
</script>

<template>
  <div class="page-shell">
    <div class="mb-4">
      <h2 class="text-3xl font-bold tracking-tight">保活记录</h2>
      <p class="text-muted-foreground mt-2">
        查看每轮保活的检测结果、限额处理与补号情况。
      </p>
    </div>

    <div class="space-y-4">
      <div class="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div class="text-sm font-medium">共计 {{ items.length }} 条记录</div>
        <div class="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" class="gap-1.5" :disabled="selectedIds.size === 0" @click="handleDelete('selected')">
            <Trash2 class="h-3.5 w-3.5" />
            删除选中
          </Button>
          <Button variant="destructive" size="sm" class="gap-1.5" @click="handleDelete('all')">
            <Trash2 class="h-3.5 w-3.5" />
            清空全部
          </Button>
        </div>
      </div>
        <div class="overflow-hidden rounded-md border">
          <Table>
            <TableHeader>
              <TableRow class="bg-muted/50 hover:bg-muted/50">
                <TableHead class="w-12 text-center">
                  <Checkbox
                    :checked="headerCheckedState"
                    @update:checked="(value) => toggleAllCurrentPage(Boolean(value))"
                  />
                </TableHead>
                <TableHead class="min-w-[180px]">时间</TableHead>
                <TableHead class="text-center">检测</TableHead>
                <TableHead class="text-center">存活</TableHead>
                <TableHead class="text-center">失效</TableHead>
                <TableHead class="text-center">限额</TableHead>
                <TableHead class="text-center">禁用 (新/累计)</TableHead>
                <TableHead class="text-center">恢复</TableHead>
                <TableHead class="text-center">补充</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              <TableRow v-if="loading">
                <TableCell colspan="9" class="h-24 text-center text-muted-foreground">保活记录加载中...</TableCell>
              </TableRow>
              <TableRow v-for="item in pagedItems" :key="item._idx">
                <TableCell class="text-center">
                  <Checkbox
                    :checked="selectedIds.has(item._idx)"
                    @update:checked="(value) => toggleSelect(item._idx, Boolean(value))"
                  />
                </TableCell>
                <TableCell class="text-sm text-muted-foreground whitespace-nowrap">{{ formatDateTime(item.timestamp) }}</TableCell>
                <TableCell class="text-center">{{ item.total_checked ?? 0 }}</TableCell>
                <TableCell class="text-center">
                  <Badge variant="success">{{ item.alive ?? 0 }}</Badge>
                </TableCell>
                <TableCell class="text-center">
                  <Badge v-if="item.dead_401" variant="destructive">{{ item.dead_401 }}</Badge>
                  <span v-else class="text-muted-foreground">0</span>
                </TableCell>
                <TableCell class="text-center">{{ item.quota_limited ?? 0 }}</TableCell>
                <TableCell class="text-center">
                  {{ item.disabled ?? 0 }}
                  <span class="text-muted-foreground">/ {{ item.disabled_total ?? item.disabled ?? 0 }}</span>
                </TableCell>
                <TableCell class="text-center">{{ item.reenabled ?? 0 }}</TableCell>
                <TableCell class="text-center">{{ item.registered ?? 0 }}</TableCell>
              </TableRow>
              <TableRow v-if="!loading && pagedItems.length === 0">
                <TableCell colspan="9" class="h-24 text-center text-muted-foreground">暂无保活记录。</TableCell>
              </TableRow>
            </TableBody>
          </Table>
        </div>

        <TablePagination
          :page="currentPage"
          :page-size="pageSize"
          :total="items.length"
          @update:page="currentPage = $event"
          @update:page-size="(size) => { pageSize = size; currentPage = 1 }"
        />
    </div>
  </div>
</template>
