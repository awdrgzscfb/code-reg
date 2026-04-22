import { bisyncCpa, getTaskStatus } from './api'

export type BisyncResult = {
  ok: boolean
  error: string | null
  started_at: number
  finished_at: number
  uploaded: number
  upload_failed: number
  downloaded: number
  download_failed: number
  remote_deleted: number
  disabled_aligned: number
  disabled_align_failed: number
}

const POLL_INTERVAL_MS = 1000
const POLL_TIMEOUT_MS = 10 * 60 * 1000

export async function runBisync(): Promise<BisyncResult> {
  const { data: before } = await getTaskStatus()
  const prevFinished: number = before?.last_bisync?.finished_at ?? 0
  await bisyncCpa()

  const deadline = Date.now() + POLL_TIMEOUT_MS
  while (Date.now() < deadline) {
    await new Promise((r) => setTimeout(r, POLL_INTERVAL_MS))
    const { data } = await getTaskStatus()
    const result = data?.last_bisync as BisyncResult | null | undefined
    if (!data?.running && result && result.finished_at > prevFinished) {
      return result
    }
  }
  throw new Error('同步超时，请查看日志')
}

export function formatBisyncSummary(result: BisyncResult): string {
  const parts: string[] = []
  parts.push(`上传 ${result.uploaded}${result.upload_failed ? `/失败 ${result.upload_failed}` : ''}`)
  parts.push(`拉取 ${result.downloaded}${result.download_failed ? `/失败 ${result.download_failed}` : ''}`)
  if (result.disabled_aligned > 0 || result.disabled_align_failed > 0) {
    parts.push(`状态对齐 ${result.disabled_aligned}${result.disabled_align_failed ? `/失败 ${result.disabled_align_failed}` : ''}`)
  }
  if (result.remote_deleted > 0) {
    parts.push(`远程已删 ${result.remote_deleted}`)
  }
  return parts.join(' · ')
}
