export const predictionTitle = 'Dự đoán tiền chất'
export const trainingSeedLabel = 'Giá trị khởi tạo huấn luyện'

export const armNames = {
  baseline: 'Mô hình cơ sở',
  augmented: 'Mô hình Uni-Mol',
} as const

const poolNames: Record<string, string> = {
  historical: 'Tập lịch sử',
  anchored_aiz: 'AiZynthFinder bổ sung',
  aizynthfinder_only: 'AiZynthFinder bổ sung',
  localretro: 'Chỉ LocalRetro',
  localretro_only: 'Chỉ LocalRetro',
  merged: 'Tập hợp nhất',
}

export function poolLabel(code: string) {
  return poolNames[code] ?? code
}
