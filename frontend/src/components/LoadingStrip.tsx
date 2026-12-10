import { useEffect, useState } from 'react'
import type { TrackState } from '../types'

/** Forme d'onde fantôme pendant l'analyse : on voit ce qui arrive et où on en est, jamais un écran figé. */
const GHOST = Array.from({ length: 96 }, (_, i) => 0.25 + 0.55 * Math.abs(Math.sin(i * 0.37) * Math.cos(i * 0.11)))

function useNow(active: boolean) {
  const [now, setNow] = useState(() => Date.now() / 1000)
  useEffect(() => {
    if (!active) return
    const t = window.setInterval(() => setNow(Date.now() / 1000), 250)
    return () => window.clearInterval(t)
  }, [active])
  return now
}

export function LoadingStrip({ state }: { state: TrackState }) {
  const waiting = state.status === 'downloading' && !!state.waitUntil
  const now = useNow(waiting)
  const remaining = waiting ? Math.ceil((state.waitUntil ?? 0) - now) : 0

  let label = state.status === 'queued' ? 'En attente : d’autres pistes sont en cours de préparation…' : 'Analyse du lien…'
  let progress: number | null = null
  if (state.status === 'downloading') {
    if (remaining > 0 && state.progress === 0) {
      label = `YouTube fait patienter ${remaining} s avant d’envoyer l’audio…`
    } else {
      label = 'Récupération de l’audio…'
      progress = state.progress
    }
  } else if (state.status === 'processing') {
    label = 'Calcul de la forme d’onde…'
    progress = 1
  }

  return (
    <div className="loading" role="status" aria-live="polite">
      <div className="ghost" aria-hidden>
        {GHOST.map((h, i) => (
          <span key={i} style={{ height: `${h * 100}%`, animationDelay: `${(i % 24) * 45}ms` }} />
        ))}
      </div>
      <div className="loading-line">
        <span>{label}</span>
        {progress !== null ? <span className="loading-pct">{Math.round(progress * 100)} %</span> : null}
      </div>
      <div className={`progress${progress === null ? ' is-indeterminate' : ''}`}>
        <span style={{ width: progress === null ? undefined : `${progress * 100}%` }} />
      </div>
    </div>
  )
}
