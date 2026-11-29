import { useState } from 'react'
import './Illustration.css'

export function Illustration({ src, alt, caption }: { src: string; alt: string; caption?: string }) {
  const [failed, setFailed] = useState(false)
  if (failed) return <span className="study-visual-unavailable">{alt} (image unavailable)</span>
  return <span className="source-illustration">
    <img src={src} alt={alt} loading="lazy" decoding="async" onError={() => setFailed(true)} />
    {caption && <span className="source-illustration-caption">{caption}</span>}
  </span>
}

export default function SourceIllustration({ src, alt }: { src?: string; alt?: string }) {
  const allowed = !!src && /^\/api\/subjects\/[^/]+\/materials\/[0-9a-f-]{36}\/images\/(?:original|image-\d|page-\d+-\d+)$/i.test(src)
  if (!allowed || !src) return <span className="study-visual-unavailable">{alt || 'Source illustration'} (image unavailable)</span>
  return <Illustration key={src} src={src} alt={alt || 'Source illustration for this explanation'} caption={`Source illustration${alt ? ` · ${alt}` : ''}`} />
}
