import { useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import { fadeGain } from '../hooks/usePlayer'
import { formatTime } from '../lib/time'

type Props = {
  peaks: number[]
  duration: number
  start: number
  end: number
  fadeIn: number
  fadeOut: number
  time: number
  onRange: (start: number, end: number) => void
  onSeek: (t: number) => void
}

const HEIGHT = 128
const BAR = 3 // 2 px de barre + 1 px d'espace
const MIN_SELECTION = 0.2

type Drag = { kind: 'start' | 'end' | 'seek'; pointerId: number }

export function Waveform({ peaks, duration, start, end, fadeIn, fadeOut, time, onRange, onSeek }: Props) {
  const wrapRef = useRef<HTMLDivElement>(null)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const [width, setWidth] = useState(0)
  const [hover, setHover] = useState<number | null>(null)
  const [drag, setDrag] = useState<Drag | null>(null)
  // La couleur d'accent change quand la pochette change (correspondance appliquée ou annulée) :
  // le canvas doit alors se redessiner, il ne suit pas les variables CSS tout seul.
  const [accentVersion, setAccentVersion] = useState(0)
  useEffect(() => {
    const observer = new MutationObserver(() => setAccentVersion((v) => v + 1))
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ['style'] })
    const scheme = window.matchMedia('(prefers-color-scheme: dark)')
    const onScheme = () => setAccentVersion((v) => v + 1)
    scheme.addEventListener('change', onScheme)
    return () => {
      observer.disconnect()
      scheme.removeEventListener('change', onScheme)
    }
  }, [])

  useLayoutEffect(() => {
    const el = wrapRef.current
    if (!el) return
    const ro = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  // Ré-échantillonne les pics serveur au nombre de barres affichables (max par barre, puis normalisation).
  const bars = useMemo(() => {
    const n = Math.max(1, Math.floor(width / BAR))
    const out = new Float32Array(n)
    for (let i = 0; i < n; i++) {
      const a = Math.floor((i * peaks.length) / n)
      const b = Math.max(a + 1, Math.floor(((i + 1) * peaks.length) / n))
      let m = 0
      for (let j = a; j < b && j < peaks.length; j++) m = Math.max(m, peaks[j])
      out[i] = m
    }
    const max = out.reduce((acc, v) => Math.max(acc, v), 0) || 1
    return out.map((v) => v / max)
  }, [peaks, width])

  useEffect(() => {
    const canvas = canvasRef.current
    const wrap = wrapRef.current
    if (!canvas || !wrap || width === 0) return
    const dpr = window.devicePixelRatio || 1
    canvas.width = width * dpr
    canvas.height = HEIGHT * dpr
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, width, HEIGHT)
    const css = getComputedStyle(wrap)
    const accent = css.getPropertyValue('--accent').trim() || '#0071e3'
    const dim = css.getPropertyValue('--wave-dim').trim() || 'rgba(120,120,128,.35)'
    const bounds = { start, end, fadeIn, fadeOut, loop: false }
    const mid = HEIGHT / 2
    bars.forEach((v, i) => {
      const t = ((i + 0.5) / bars.length) * duration
      const inside = t >= start && t <= end
      const gain = inside ? Math.max(fadeGain(t, bounds), 0.06) : 1
      const h = Math.max(2, v * (HEIGHT - 16) * gain)
      ctx.globalAlpha = inside ? (t <= time ? 1 : 0.5) : 1
      ctx.fillStyle = inside ? accent : dim
      ctx.beginPath()
      ctx.roundRect(i * BAR, mid - h / 2, BAR - 1, h, 1)
      ctx.fill()
    })
    ctx.globalAlpha = 1
  }, [bars, width, duration, start, end, fadeIn, fadeOut, time, accentVersion])

  const timeAt = (clientX: number) => {
    const rect = wrapRef.current!.getBoundingClientRect()
    return Math.min(duration, Math.max(0, ((clientX - rect.left) / rect.width) * duration))
  }

  const apply = (kind: Drag['kind'], t: number) => {
    if (kind === 'start') onRange(Math.min(t, end - MIN_SELECTION), end)
    else if (kind === 'end') onRange(start, Math.max(t, start + MIN_SELECTION))
    else onSeek(t)
  }

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return
    const handle = (e.target as HTMLElement).closest<HTMLElement>('[data-handle]')
    const kind = (handle?.dataset.handle as Drag['kind'] | undefined) ?? 'seek'
    e.currentTarget.setPointerCapture(e.pointerId)
    setDrag({ kind, pointerId: e.pointerId })
    if (kind === 'seek') apply('seek', timeAt(e.clientX))
    handle?.focus()
  }
  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    const t = timeAt(e.clientX)
    setHover(t)
    if (drag && drag.pointerId === e.pointerId) apply(drag.kind, t)
  }
  const endDrag = (e: PointerEvent<HTMLDivElement>) => {
    if (drag?.pointerId === e.pointerId) setDrag(null)
  }

  const onHandleKey = (kind: 'start' | 'end') => (e: KeyboardEvent<HTMLDivElement>) => {
    const step = e.shiftKey ? 1 : e.altKey ? 0.01 : 0.1
    const value = kind === 'start' ? start : end
    const next: Record<string, number> = {
      ArrowLeft: value - step,
      ArrowDown: value - step,
      ArrowRight: value + step,
      ArrowUp: value + step,
      PageDown: value - 5,
      PageUp: value + 5,
      Home: 0,
      End: duration,
    }
    if (!(e.key in next)) return
    e.preventDefault()
    e.stopPropagation()
    apply(kind, Math.min(duration, Math.max(0, next[e.key])))
  }

  const pct = (t: number) => `${(t / duration) * 100}%`

  return (
    <div
      ref={wrapRef}
      className={`wave${drag ? ' is-dragging' : ''}`}
      style={{ height: HEIGHT }}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={endDrag}
      onPointerCancel={endDrag}
      onPointerLeave={() => setHover(null)}
    >
      <canvas ref={canvasRef} style={{ width: '100%', height: HEIGHT }} aria-hidden />
      <div className="wave-frame" style={{ left: pct(start), width: pct(end - start) }}>
        {(['start', 'end'] as const).map((kind) => (
          <div
            key={kind}
            className={`wave-handle is-${kind}`}
            data-handle={kind}
            role="slider"
            tabIndex={0}
            aria-label={kind === 'start' ? 'Début de la coupe' : 'Fin de la coupe'}
            aria-valuemin={0}
            aria-valuemax={Math.round(duration * 100) / 100}
            aria-valuenow={Math.round((kind === 'start' ? start : end) * 100) / 100}
            aria-valuetext={formatTime(kind === 'start' ? start : end)}
            onKeyDown={onHandleKey(kind)}
          >
            <span className="wave-grip" />
          </div>
        ))}
      </div>
      <div className="wave-playhead" style={{ left: pct(time) }} />
      {hover !== null && !drag ? (
        <div className="wave-hover" style={{ left: pct(hover) }}>
          <span>{formatTime(hover)}</span>
        </div>
      ) : null}
    </div>
  )
}
