import { api } from '@/api/client'
import type { components } from '@/api/schema'

export type Job = components['schemas']['JobView']
export type State = Job['status']
export type Model = components['schemas']['ModelView']
export type Run = components['schemas']['ResultView']['runs'][number]

export const stateNames: Record<string, string> = {
  QUEUED: 'Đang chờ', RUNNING: 'Đang chạy', SUCCEEDED: 'Hoàn thành', FAILED: 'Thất bại',
  CANCELLED: 'Đã hủy', CANCEL_REQUESTED: 'Đã yêu cầu hủy', VALIDATING: 'Đang xác minh đầu vào',
  LOADING_FROZEN: 'Đang nạp mô hình', LOADING_FEATURES: 'Đang đọc feature cache',
  RANKING: 'Đang suy luận', PERSISTING: 'Đang lưu kết quả', REQUEUED: 'Đã đưa lại vào hàng đợi',
  AVAILABLE: 'Sẵn sàng', VERIFIED: 'Đã xác minh', INCOMPATIBLE: 'Chưa đạt đối chiếu',
  UNVERIFIED: 'Chưa xác minh', IDLE: 'Đang chờ việc', BUSY: 'Đang xử lý', OFFLINE: 'Mất heartbeat',
  STOPPED: 'Đã dừng', UNAVAILABLE: 'Chưa khả dụng',
}
export const armNames = { baseline: 'Prior + 2D baseline', augmented: 'Uni-Mol augmented' } as const
export const activeJob = (job: Job) => job.status === 'QUEUED' || job.status === 'RUNNING'
export const getCapabilities = async (signal?: AbortSignal) =>
  (await api.GET('/api/v1/capabilities', { signal })).data!

export function modelLabel(model: Model) {
  return armNames[model.arm] + ' · ' + model.pool + ' · seed ' + model.seed
}
