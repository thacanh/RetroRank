import type { components } from '@/api/schema'
import { Empty, formatNumber } from '@/components/shared'
import { Badge } from '@/components/ui/badge'
import { poolLabel } from './labels'

type PoolList = components['schemas']['PoolDetail'][]

const priorDescriptions: Record<string, string> = {
  historical: 'Điểm gốc đã lưu từ bộ sinh.',
  anchored_aiz: 'Điểm chuẩn hóa theo thứ hạng trước khi giới hạn 10 ứng viên.',
  localretro: 'Điểm chuẩn hóa theo thứ hạng trước khi giới hạn 10 ứng viên.',
  merged: 'Lấy điểm chuẩn hóa lớn nhất theo thứ hạng giữa các nguồn. Khi đồng điểm, dùng định danh chuẩn hóa.',
}

export function CompactPoolDisclosure({ lists }: { lists: PoolList }) {
  return <details className="rr-section">
    <summary>Danh sách ứng viên theo tập</summary>
    <p className="rr-scope">Xem thứ tự gốc và điểm ưu tiên ban đầu của từng phương án đã lưu.</p>
    <CompactPoolResults lists={lists} />
  </details>
}

function CompactPoolResults({ lists }: { lists: PoolList }) {
  return lists.map(list => <section key={list.pool_code} className="panel panel-padded rr-section">
    <div className="rr-panel-title">
      <div><h2>{poolLabel(list.pool_code)}</h2><p className="description">{priorDescriptions[list.pool_code] ?? list.prior_semantics}</p></div>
      <Badge tone={list.covered ? 'good' : 'attention'}>{list.covered ? 'Có phương án tham chiếu' : list.covered === false ? 'Ngoài danh sách' : 'Chưa nhập'}</Badge>
    </div>
    {list.reference_ranks && <p className="rr-scope">
      Hạng tham chiếu, giá trị khởi tạo {list.reference_ranks.seed}: gốc {list.reference_ranks.prior_rank} ·
      cơ sở {list.reference_ranks.baseline_rank} · Uni-Mol {list.reference_ranks.augmented_rank}.
    </p>}
    {list.candidates.length ? <div className="table-scroll" tabIndex={0} role="region" aria-label={'Ứng viên ' + poolLabel(list.pool_code)}>
      <table><thead><tr><th>Hạng gốc</th><th>SMILES tiền chất</th><th>Điểm ưu tiên ban đầu</th><th>Nguồn ứng viên</th></tr></thead>
        <tbody>{list.candidates.map(candidate => <tr key={candidate.prior_rank}><td>{formatNumber(candidate.prior_rank)}</td>
          <td><code className="rr-smiles">{candidate.reactants_smiles}</code></td><td>{formatNumber(candidate.prior)}</td>
          <td>{[candidate.source_aizynthfinder && 'AiZynthFinder', candidate.source_localretro && 'LocalRetro'].filter(Boolean).join(' · ') || '—'}</td>
        </tr>)}</tbody>
      </table>
    </div> : <Empty>Chưa có danh sách ứng viên cho tập này.</Empty>}
  </section>)
}
