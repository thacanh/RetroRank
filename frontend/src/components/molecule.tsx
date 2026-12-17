import { useEffect, useState } from 'react'
import { Loading } from './shared'

type RDKitModule = Awaited<ReturnType<(typeof import('@rdkit/rdkit'))['default']>>
let runtime: Promise<RDKitModule> | undefined
const depictions = new Map<string, Promise<string>>()

function loadRenderer() {
  runtime ??= Promise.all([
    import('@rdkit/rdkit'),
    import('@rdkit/rdkit/RDKit_minimal.wasm?url'),
  ]).then(([loader, wasm]) => loader.default({ locateFile: () => wasm.default }))
    .catch(error => { runtime = undefined; throw error })
  return runtime
}

export async function canonicalizeMolecule(smiles: string) {
  if (smiles.length > 1024 || !/^[\x21-\x7e]+$/.test(smiles)) return null
  return canonicalForm(smiles)
}

export async function canonicalizeDrawing(molfile: string) {
  if (molfile.length > 4096) return null
  return canonicalForm(molfile)
}

async function canonicalForm(structure: string) {
  const rdkit = await loadRenderer()
  const mol = rdkit.get_mol(structure)
  if (!mol) return null
  try {
    if (!mol.is_valid()) return null
    const canonical = mol.get_smiles()
    return canonical.length <= 1024 ? canonical : null
  } finally {
    mol.delete()
  }
}

function render(smiles: string) {
  const existing = depictions.get(smiles)
  if (existing) return existing
  if (smiles.length > 4096 || !/^[\x21-\x7e]+$/.test(smiles)) return Promise.reject(new Error('Unsupported SMILES'))
  const image = loadRenderer().then(rdkit => {
    const mol = rdkit.get_mol(smiles)
    if (!mol) throw new Error('Invalid SMILES')
    try {
      if (!mol.is_valid()) throw new Error('Invalid SMILES')
      const canvas = document.createElement('canvas')
      canvas.width = 480
      canvas.height = 224
      mol.draw_to_canvas(canvas, -1, -1)
      return canvas.toDataURL('image/png')
    } finally {
      mol.delete()
    }
  }).catch(error => { depictions.delete(smiles); throw error })
  if (depictions.size >= 32) depictions.delete(depictions.keys().next().value!)
  depictions.set(smiles, image)
  return image
}

function Depiction({ smiles, label }: { smiles: string; label: string }) {
  const [image, setImage] = useState<string | null>()
  useEffect(() => {
    let active = true
    void render(smiles).then(src => { if (active) setImage(src) }).catch(() => { if (active) setImage(null) })
    return () => { active = false }
  }, [smiles])
  return <figure className="molecule-figure">
    <figcaption>{label}</figcaption>
    {image === undefined && <Loading>Đang vẽ cấu trúc…</Loading>}
    {image === null && <p className="rr-scope">Không vẽ được cấu trúc. Xem SMILES bên dưới.</p>}
    {image && <img src={image} alt={'Cấu trúc ' + label} width={480} height={224} />}
    <code className="rr-smiles">{smiles}</code>
  </figure>
}

export function Molecule(props: { smiles: string; label: string }) {
  return <Depiction key={props.smiles} {...props} />
}
