import type { Data, Layout } from 'plotly.js'
import { useMemo } from 'react'
import { Plot } from '@/features/benchmark/charts'
import type { Run } from './data'

export type ChartMode = 'flow' | 'change' | 'score'
type Candidate = Run['rankings'][number]
const ordinary = '#6385a6'
const reference = '#8d519b'

function chart(rows: Candidate[], mode: ChartMode, referenceId?: number | null): { data: Data[]; layout: Partial<Layout>; label: string } {
  const axes: Partial<Layout> = { height: 335, margin: { t: 12, l: 56, r: 25, b: 48 }, legend: { orientation: 'h', y: -0.22 } }
  const color = (row: Candidate) => row.prior_rank === referenceId ? reference : ordinary
  if (mode === 'flow') {
    const groups = new Set<boolean>()
    const traces: Data[] = [...rows].sort((a, b) => Number(a.prior_rank === referenceId) - Number(b.prior_rank === referenceId)).map(row => {
      const match = row.prior_rank === referenceId
      const showlegend = !groups.has(match)
      groups.add(match)
      return {
        type: 'scatter', mode: 'lines+markers', x: ['Prior rank', 'Rank mới'], y: [row.prior_rank, row.rank],
        name: match ? 'Reference đã ghi' : 'Ứng viên', legendgroup: String(match), showlegend,
        line: { color: color(row), width: match ? 4 : 1.75 }, marker: { size: match ? 10 : 6 },
        hovertemplate: `Ứng viên #${row.prior_rank} · %{x} %{y}<extra></extra>`,
      }
    })
    return { data: traces, label: 'Biểu đồ biến động thứ hạng', layout: {
      ...axes, yaxis: { title: { text: 'Thứ hạng' }, autorange: 'reversed', dtick: 1, gridcolor: '#e5edf5' },
      xaxis: { type: 'category', categoryorder: 'array', categoryarray: ['Prior rank', 'Rank mới'], range: [-0.22, 1.22] },
    } }
  }
  const score = mode === 'score'
  const title = score ? 'Raw model score' : 'Prior rank − rank mới'
  const data: Data[] = [{
    type: 'bar', orientation: 'h', x: rows.map(row => score ? row.score : row.rank_change),
    y: rows.map(row => '#' + row.prior_rank), marker: { color: rows.map(color) },
    hovertemplate: 'Ứng viên %{y} · %{x:.7g}<extra></extra>',
  }]
  return { data, label: score ? 'Phân bố raw model score' : 'Mức thay đổi hạng theo ứng viên', layout: {
    ...axes, xaxis: { title: { text: title }, gridcolor: '#e5edf5', zeroline: true },
    yaxis: { autorange: 'reversed', type: 'category', title: { text: 'Ứng viên' } },
  } }
}

export function RankChart({ rows, mode, referenceId }: { rows: Candidate[]; mode: ChartMode; referenceId?: number | null }) {
  const plot = useMemo(() => chart(rows, mode, referenceId), [rows, mode, referenceId])
  return <Plot key={mode} {...plot} />
}
