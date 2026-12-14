import type { Data, Layout } from 'plotly.js'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Empty, Feedback, Loading } from '@/components/shared'
import { armLabels, metricNames, palette, shortPools, type Metric, type Pool } from './data'

const styles = { font: { family: 'Segoe UI, system-ui, sans-serif', color: '#223950', size: 12 }, paper_bgcolor: '#ffffff', plot_bgcolor: '#ffffff' }
const armColors: Record<string, string> = { prior: '#687b93', baseline: '#2762a4', augmented: '#7961a2' }

export function Plot({ data, layout, label }: { data: Data[]; layout: Partial<Layout>; label: string }) {
  const ref = useRef<HTMLDivElement>(null)
  const [state, setState] = useState<'loading' | 'ready' | 'error'>('loading')
  useEffect(() => {
    let active = true
    const node = ref.current
    let cleanup: (() => void) | undefined
    if (!node) return
    void import('plotly.js-basic-dist-min').then(async ({ default: plotly }) => {
      if (!active) return
      cleanup = () => { plotly.purge(node) }
      await plotly.react(node, data, { ...styles, ...layout }, { responsive: true, displaylogo: false, displayModeBar: false, staticPlot: false })
      if (active) setState('ready')
    }).catch(() => {
      if (active) setState('error')
    })
    return () => { active = false; cleanup?.() }
  }, [data, layout])
  return <div className="rr-plot" role="img" aria-label={label} aria-busy={state === 'loading'}>
    {state === 'loading' && <Loading>Đang vẽ biểu đồ…</Loading>}
    {state === 'error' && <Feedback>Không vẽ được biểu đồ. Có thể xem số liệu trong bảng.</Feedback>}
    <div ref={ref} />
  </div>
}

const percentLayout: Partial<Layout> = {
  height: 310, margin: { t: 18, r: 20, b: 65, l: 53 },
  yaxis: { title: { text: 'Tỷ lệ (%)' }, range: [0, 105], gridcolor: '#e9eef6', ticksuffix: '%' },
  xaxis: { automargin: true },
}
const performanceLayout: Partial<Layout> = { ...percentLayout, barmode: 'group', legend: { orientation: 'h', y: -0.25 }, height: 335 }
const effectLayout: Partial<Layout> = {
  height: 335, margin: { t: 15, r: 18, b: 60, l: 115 },
  xaxis: { title: { text: 'Hiệu ứng (điểm phần trăm)' }, zeroline: true, zerolinecolor: '#496477', zerolinewidth: 1.5, rangemode: 'tozero', gridcolor: '#e9eef6', automargin: true },
  yaxis: { automargin: true, autorange: 'reversed' },
}

export function CoverageChart({ pools }: { pools: Pool[] }) {
  const data = useMemo<Data[]>(() => [{
    type: 'bar', x: pools.map(pool => shortPools[pool.code] ?? pool.label), y: pools.map(pool => 100 * pool.coverage),
    marker: { color: pools.map(pool => palette[pool.code]) },
    customdata: pools.map(pool => [pool.covered_reactions, pool.full_test_reactions]),
    hovertemplate: '%{x}<br>%{y:.2f}% · %{customdata[0]}/%{customdata[1]}<extra></extra>',
  }], [pools])
  return pools.length ? <Plot data={data} layout={percentLayout} label="Coverage trên official test" /> : <Empty>Chưa có dữ liệu Coverage.</Empty>
}

export function PerformanceChart({ rows, metric }: { rows: Metric[]; metric: string }) {
  const data = useMemo<Data[]>(() => Object.keys(armColors).flatMap(arm => {
    const values = rows.filter(row => row.metric === metric && row.arm === arm)
    return values.length ? [{
      type: 'bar' as const, name: armLabels[arm], marker: { color: armColors[arm] },
      x: values.map(row => shortPools[row.pool_code] ?? row.pool_code),
      y: values.map(row => row.value * 100),
      customdata: values.map(row => row.n_reactions),
      hovertemplate: '%{x}<br>%{y:.3f}% · n=%{customdata}<extra>%{fullData.name}</extra>',
    }] : []
  }), [rows, metric])
  return data.length ? <Plot data={data} layout={performanceLayout} label={'So sánh ' + metricNames[metric]} /> : <Empty>Không có chỉ số theo bộ lọc này.</Empty>
}

export function EffectChart({ rows }: { rows: Metric[] }) {
  const data = useMemo<Data[]>(() => [{
    type: 'scatter', mode: 'markers',
    x: rows.map(row => 100 * row.value),
    y: rows.map(row => row.kind === 'cross_inference'
      ? (shortPools[row.comparison_pool_code ?? ''] ?? '') + ' → ' + shortPools[row.pool_code]
      : shortPools[row.pool_code] ?? row.pool_code),
    marker: { color: rows.map(row => palette[row.pool_code]), size: 10 },
    error_x: {
      type: 'data', symmetric: false, visible: true, thickness: 1.6, width: 4,
      array: rows.map(row => 100 * Math.max(0, (row.ci?.high ?? row.value) - row.value)),
      arrayminus: rows.map(row => 100 * Math.max(0, row.value - (row.ci?.low ?? row.value))),
    },
    customdata: rows.map(row => [(row.ci?.low ?? row.value) * 100, (row.ci?.high ?? row.value) * 100, row.n_reactions]),
    hovertemplate: '%{y}<br>%{x:.3f} pp<br>CI 95% [%{customdata[0]:.3f}, %{customdata[1]:.3f}]<br>n=%{customdata[2]}<extra></extra>',
  }], [rows])
  return rows.length ? <Plot data={data} layout={effectLayout} label="Hiệu ứng và khoảng tin cậy 95 phần trăm" /> : <Empty>Không có kết quả hoặc CI đã công bố cho bộ lọc này.</Empty>
}
