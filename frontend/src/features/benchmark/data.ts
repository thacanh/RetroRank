import { api } from '@/api/client'
import type { components, paths } from '@/api/schema'

export type Overview = components['schemas']['Overview']
export type Metric = components['schemas']['MetricView']
export type Pool = components['schemas']['PoolView']
export type Filters = NonNullable<paths['/api/v1/benchmark/summary']['get']['parameters']['query']>
export type Protocol = NonNullable<Filters['protocol_id']>
export type Cohort = NonNullable<Filters['cohort']>

export const poolNames: Record<string, string> = {
  historical: 'Historical', anchored_aiz: 'Anchored AiZynthFinder', localretro: 'LocalRetro-only', merged: 'Merged Union',
}
export const shortPools: Record<string, string> = {
  historical: 'Historical', anchored_aiz: 'Anchored AiZ', localretro: 'LocalRetro', merged: 'Merged',
}
export const palette: Record<string, string> = {
  historical: '#234f87', anchored_aiz: '#238287', localretro: '#a46a29', merged: '#705ea4',
}
export const armLabels: Record<string, string> = {
  prior: 'Generator prior', baseline: 'Prior + 2D', augmented: 'Uni-Mol augmented', difference: 'Augmented − baseline',
}
export const metricNames: Record<string, string> = {
  coverage: 'Coverage', top1: 'Top-1', top3: 'Top-3', top5: 'Top-5', top10: 'Top-10', mrr: 'MRR',
}
export const permittedMetrics = ['top1', 'top3', 'top5', 'top10', 'mrr'] as const
export type PerformanceMetric = typeof permittedMetrics[number]

export function number(value: number) {
  return new Intl.NumberFormat('vi-VN').format(value)
}

export function showMetric(value: number, unit: string) {
  const formatted = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 3 }).format(value * 100)
  return formatted + (unit === 'PROPORTION_DIFFERENCE' ? ' pp' : '%')
}

export function intervalLabel(method: string) {
  return method === 'crossed-product-seed-bootstrap' ? 'Crossed product × seed' : 'Product-cluster'
}

export function effectSubset(values: Metric[], method: string, kind?: string) {
  return values.filter(row => row.ci?.method === method && (!kind || row.kind === kind))
}

export async function getOverview(signal?: AbortSignal) {
  return (await api.GET('/api/v1/benchmark/overview', { signal })).data!
}

export async function getSummary(filters: Filters, signal?: AbortSignal) {
  return (await api.GET('/api/v1/benchmark/summary', { params: { query: filters }, signal })).data!
}

export function exportPath(filters: Filters, format: 'csv' | 'json') {
  const query = new URLSearchParams({ format })
  for (const [key, value] of Object.entries(filters)) if (value != null) query.set(key, String(value))
  return '/api/v1/benchmark/exports?' + query
}
