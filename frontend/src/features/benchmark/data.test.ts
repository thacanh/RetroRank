import { describe, expect, it } from 'vitest'
import { effectSubset, exportPath, showMetric, type Metric } from './data'

describe('Benchmark Replay formatting', () => {
  it('distinguishes proportions from percentage point differences', () => {
    expect(showMetric(0.006700125470514429, 'PROPORTION_DIFFERENCE')).toBe('0,67 pp')
    expect(showMetric(-0.016098584163607762, 'PROPORTION_DIFFERENCE')).toBe('-1,61 pp')
    expect(showMetric(0.8, 'PROPORTION')).toBe('80%')
  })

  it('keeps selected protocol, cohort, pool and training seed on export', () => {
    const url = exportPath({ protocol_id: 'primary', cohort: 'common_covered', pool: 'merged', seed: 48 }, 'json')
    expect(Object.fromEntries(new URL(url, 'http://localhost').searchParams)).toEqual({
      format: 'json', protocol_id: 'primary', cohort: 'common_covered', pool: 'merged', seed: '48',
    })
  })

  it('does not mix or synthesize confidence intervals', () => {
    const product = { kind: 'increment', ci: { method: 'product-cluster-bootstrap' } } as Metric
    const crossed = { kind: 'transfer', ci: { method: 'crossed-product-seed-bootstrap' } } as Metric
    const missing = { kind: 'performance', ci: null } as Metric
    expect(effectSubset([product, missing, crossed], 'crossed-product-seed-bootstrap')).toEqual([crossed])
    expect(effectSubset([crossed, missing], 'crossed-product-seed-bootstrap', 'increment')).toEqual([])
  })
})
