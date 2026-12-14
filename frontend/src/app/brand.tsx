import { FlaskConical } from 'lucide-react'
import { Link } from 'react-router-dom'

export function Brand({ linked = true }: { linked?: boolean }) {
  const wordmark = <><span className="brand-icon"><FlaskConical size={21} aria-hidden="true" /></span><span>RetroRank</span></>
  return linked ? <Link to="/" className="brand">{wordmark}</Link> : <div className="brand">{wordmark}</div>
}
