import { useState, type MouseEvent } from 'react'
import { Button } from '@/components/ui/button'
import { Field } from '@/components/shared'

const width = 480
const height = 214
const elements = ['C', 'O', 'N', 'Cl', 'F', 'S'] as const
type Element = typeof elements[number]
type Atom = { element: Element; x: number; y: number }
type Bond = { from: number; to: number; order: number }
type Sketch = { atoms: Atom[]; bonds: Bond[]; active: number | null }
const empty: Sketch = { atoms: [], bonds: [], active: null }

export function toMolfile({ atoms, bonds }: Pick<Sketch, 'atoms' | 'bonds'>) {
  const count = (value: number) => String(value).padStart(3)
  const coordinate = (value: number) => (value / 30).toFixed(4).padStart(10)
  return [
    'RetroRank', '  RetroRank', '',
    `${count(atoms.length)}${count(bonds.length)}  0  0  0  0  0  0  0  0999 V2000`,
    ...atoms.map(atom => `${coordinate(atom.x)}${coordinate(-atom.y)}    0.0000 ${atom.element.padEnd(3)} 0  0  0  0  0  0  0  0  0  0  0  0`),
    ...bonds.map(bond => `${count(bond.from + 1)}${count(bond.to + 1)}${count(bond.order)}  0  0  0  0`),
    'M  END', '',
  ].join('\n')
}

export function Drawing({ onStructure, disabled }: { onStructure: (molfile: string) => void; disabled: boolean }) {
  const [steps, setSteps] = useState([empty])
  const [active, setActive] = useState<number | null>(null)
  const [element, setElement] = useState<Element>('C')
  const [order, setOrder] = useState(1)
  const { atoms, bonds } = steps.at(-1)!

  function addAtom(event: MouseEvent<SVGSVGElement>) {
    if (disabled || atoms.length >= 24) return
    const rect = event.currentTarget.getBoundingClientRect()
    const x = Math.max(15, Math.min(width - 15, Math.round((event.clientX - rect.left) * width / rect.width)))
    const y = Math.max(15, Math.min(height - 15, Math.round((event.clientY - rect.top) * height / rect.height)))
    const nextBonds = active === null ? bonds : [...bonds, { from: active, to: atoms.length, order }]
    setSteps(old => [...old.slice(-64), { atoms: [...atoms, { element, x, y }], bonds: nextBonds, active: atoms.length }])
    setActive(atoms.length)
  }

  function chooseAtom(index: number) {
    if (active === index) { setActive(null); return }
    if (active !== null) {
      const from = Math.min(active, index)
      const to = Math.max(active, index)
      const nextBonds = bonds.filter(bond => !((bond.from === from && bond.to === to) || (bond.from === to && bond.to === from)))
      setSteps(old => [...old.slice(-64), { atoms, bonds: [...nextBonds, { from, to, order }], active: index }])
    }
    setActive(index)
  }

  return <div>
    <p className="rr-scope">Chọn nguyên tử rồi bấm lên khung để thêm. Bấm hai nguyên tử để nối hoặc đổi bậc liên kết. Dùng SMILES nếu cấu trúc có lập thể.</p>
    <div className="rr-controls">
      <Field id="drawing-element" label="Nguyên tử">
        <select id="drawing-element" value={element} disabled={disabled} onChange={event => setElement(event.target.value as Element)}>
          {elements.map(atom => <option key={atom}>{atom}</option>)}
        </select>
      </Field>
      <Field id="drawing-order" label="Liên kết">
        <select id="drawing-order" value={order} disabled={disabled} onChange={event => setOrder(Number(event.target.value))}>
          <option value={1}>Đơn</option><option value={2}>Đôi</option><option value={3}>Ba</option>
        </select>
      </Field>
    </div>
    <div className="structure-canvas">
      <svg aria-label="Khung vẽ khung phân tử" viewBox={`0 0 ${width} ${height}`} onClick={addAtom}>
        {bonds.map(({ from, to, order }) => {
          const a = atoms[from], b = atoms[to]
          const length = Math.hypot(b.x - a.x, b.y - a.y) || 1
          return <g key={`${from}-${to}`}>{Array.from({ length: order }, (_, index) => {
            const shift = 4 * (index - (order - 1) / 2)
            const dx = shift * (b.y - a.y) / length
            const dy = shift * (a.x - b.x) / length
            return <line key={index} x1={a.x + dx} y1={a.y + dy} x2={b.x + dx} y2={b.y + dy} />
          })}</g>
        })}
      </svg>
      {atoms.map((atom, index) => <button type="button" key={index} disabled={disabled}
        aria-label={`Nguyên tử ${atom.element} ${index + 1}`} aria-pressed={index === active}
        style={{ left: `${atom.x / width * 100}%`, top: `${atom.y / height * 100}%` }}
        onClick={() => chooseAtom(index)}>{atom.element}</button>)}
    </div>
    <div className="button-row">
      <Button type="button" disabled={disabled || !atoms.length} onClick={() => onStructure(toMolfile({ atoms, bonds }))}>Dùng bản vẽ</Button>
      <Button type="button" variant="outline" disabled={disabled || steps.length < 2} onClick={() => {
        setActive(steps.at(-2)!.active)
        setSteps(old => old.slice(0, -1))
      }}>Hoàn tác</Button>
      <Button type="button" variant="outline" disabled={disabled || !atoms.length} onClick={() => { setActive(null); setSteps([empty]) }}>Xóa bản vẽ</Button>
    </div>
  </div>
}
