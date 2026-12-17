import { useState } from 'react'
import { Link } from 'react-router-dom'
import type { components } from '@/api/schema'
import { Molecule } from '@/components/molecule'
import { Field } from '@/components/shared'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { armNames, poolLabel, trainingSeedLabel } from './labels'

type Ranking = components['schemas']['ArchivedRanking']
type Order = 'prior_rank' | 'baseline_rank' | 'augmented_rank'
export function ArchivedComparison({ result, showLink = false }: { result: Ranking; showLink?: boolean }) {
  const [order, setOrder] = useState<Order>('augmented_rank')
  const [selection, setSelection] = useState(0)
  const rows = [...result.candidates].sort((left, right) => left[order] - right[order])
  const selected = rows.find(row => row.prior_rank === selection) ?? rows[0]
  const title = 'Thứ hạng đã lưu #' + result.reaction_id
  const selectId = 'paper-order-' + result.reaction_id
  return <div className="rr-section">
    <div className="rr-panel-title"><h3>{title}</h3><Badge tone="blue">Kết quả công bố</Badge></div>
    <p className="description">Giao thức chính · {trainingSeedLabel}: {result.seed} · Bản {result.release}</p>
    {rows.length ? <>
      <h4>Tập lịch sử · {rows.length} ứng viên</h4>
      <p>Hạng của phương án tham chiếu: gốc {result.prior_reference_rank} · cơ sở {result.baseline_reference_rank} ·
        Uni-Mol {result.augmented_reference_rank}.</p>
      <p className="rr-scope">Hạng 1 là cao nhất. Chênh lệch bằng hạng của mô hình cơ sở trừ hạng của mô hình Uni-Mol. Điểm dùng để xếp hạng trong từng mô hình.</p>
      <Field id={selectId} label="Sắp xếp ứng viên theo">
        <select id={selectId} value={order} onChange={event => setOrder(event.target.value as Order)}>
          <option value="prior_rank">Hạng gốc của bộ sinh</option>
          <option value="baseline_rank">{armNames.baseline}</option>
          <option value="augmented_rank">{armNames.augmented}</option>
        </select>
      </Field>
      <div className="table-scroll" tabIndex={0} role="region" aria-label={title}>
        <table>
          <thead><tr><th>Ứng viên</th><th>Hạng gốc</th><th>Hạng cơ sở</th><th>Hạng Uni-Mol</th><th>Chênh lệch hạng</th>
            <th>Điểm mô hình cơ sở</th><th>Điểm mô hình Uni-Mol</th></tr></thead>
          <tbody>{rows.map(row => {
            const change = row.baseline_rank - row.augmented_rank
            return <tr key={row.prior_rank}>
              <td><Button type="button" variant="outline" aria-pressed={selected?.prior_rank === row.prior_rank}
                onClick={() => setSelection(row.prior_rank)}>Xem ứng viên {row.prior_rank}</Button>
                {row.smiles === result.reference && <Badge tone="blue">Tham chiếu</Badge>}
                <br /><code className="rr-smiles">{row.smiles}</code></td>
              <td>{row.prior_rank}</td><td>{row.baseline_rank}</td><td>{row.augmented_rank}</td>
              <td>{change > 0 ? '+' + change : change}</td>
              <td>{row.baseline_score.toPrecision(7)}</td><td>{row.augmented_score.toPrecision(7)}</td>
            </tr>
          })}</tbody>
        </table>
      </div>
      {selected && <div className="molecule-grid rr-section">
        {result.product_smiles && <Molecule smiles={result.product_smiles} label="Sản phẩm đã lưu" />}
        <Molecule smiles={selected.smiles} label={'Phương án tiền chất ' + selected.prior_rank} />
      </div>}
    </> : <p>Phản ứng này không có bảng ứng viên đã lưu trong tập lịch sử.</p>}
    <h4>Hạng của phương án tham chiếu trong các tập thay thế</h4>
    <div className="table-scroll" tabIndex={0} role="region" aria-label={'Tập thay thế #' + result.reaction_id}>
      <table><thead><tr><th>Tập ứng viên</th><th>Số ứng viên</th><th>Hạng gốc</th><th>Hạng cơ sở</th><th>Hạng Uni-Mol</th></tr></thead>
        <tbody>{result.pool_ranks.map(pool => <tr key={pool.pool}>
          <td>{poolLabel(pool.pool)}</td><td>{pool.candidate_count}</td>
          <td>{pool.prior_rank ?? '—'}</td><td>{pool.baseline_rank ?? '—'}</td><td>{pool.augmented_rank ?? '—'}</td>
        </tr>)}</tbody></table>
    </div>
    <p className="rr-scope">Dấu gạch ngang chỉ trường hợp phương án tham chiếu nằm ngoài danh sách. Với các tập thay thế, kho kết quả của giao thức chính lưu hạng tham chiếu.</p>
    {showLink && <Button asChild variant="outline"><Link to={'/samples/' + result.reaction_id}>Mở mẫu và chọn giá trị khởi tạo</Link></Button>}
    <details className="rr-section"><summary>Nguồn kết quả</summary>
      <p>{result.protocol} · <a href="https://doi.org/10.5281/zenodo.24017777">Kho dữ liệu nghiên cứu</a></p>
      {Object.entries(result.member_sha256).map(([arm, sha]) => <p key={arm}>
        {armNames[arm as keyof typeof armNames] ?? arm} · <code className="rr-smiles">{sha}</code>
      </p>)}
    </details>
  </div>
}
