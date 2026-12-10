import { useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'
import { fadeGain } from '../hooks/usePlayer'
import { formatTime } from '../lib/time'
import { barsFor, follow, panBy, zoomAt, type Hires, type View } from '../lib/zoom'

type Props = {
  peaks: number[]
  /** Pics fins (100/s), chargés au premier zoom ; null = pics globaux étirés en attendant. */
  hires: Hires | null
  duration: number
  view: View
  onView: (view: View) => void
  start: number
  end: number
  fadeIn: number
  fadeOut: number
  time: number
  onRange: (start: number, end: number) => void
  onSeek: (t: number) => void
  onDragChange?: (dragging: boolean) => void
}

const HEIGHT = 128
const BAR = 3 // 2 px de barre + 1 px d'espace
const MIN_SELECTION = 0.2
/** Défilement en bord pendant le glissement d'une poignée : fraction de la vue par seconde, au maximum. */
const EDGE_SPEED = 0.6

type Drag = { kind: 'start' | 'end' | 'seek'; pointerId: number }

export function Waveform(p: Props) {
  const { peaks, hires, duration, view, start, end, fadeIn, fadeOut, time } = p
  const wrapRef = useRef<HTMLDivElement>(null)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const [width, setWidth] = useState(0)
  const [hover, setHover] = useState<number | null>(null)
  const [drag, setDrag] = useState<Drag | null>(null)
  const latest = useRef(p)
  latest.current = p
  const pointerX = useRef(0)

  // La couleur d'accent change quand la pochette change : le canvas doit alors se redessiner.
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

  const span = view.end - view.start
  const bars = useMemo(
    () => barsFor(view, Math.floor(width / BAR), peaks, duration, hires),
    [view, width, peaks, duration, hires],
  )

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
      const t = view.start + ((i + 0.5) / bars.length) * span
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
  }, [bars, width, view.start, span, start, end, fadeIn, fadeOut, time, accentVersion])

  const timeAt = (clientX: number) => {
    const rect = wrapRef.current!.getBoundingClientRect()
    const v = latest.current.view
    const ratio = (clientX - rect.left) / rect.width
    return Math.min(latest.current.duration, Math.max(0, v.start + ratio * (v.end - v.start)))
  }

  const apply = (kind: Drag['kind'], t: number) => {
    const { start, end, onRange, onSeek } = latest.current
    if (kind === 'start') onRange(Math.min(t, end - MIN_SELECTION), end)
    else if (kind === 'end') onRange(start, Math.max(t, start + MIN_SELECTION))
    else onSeek(t)
  }

  // Molette : Ctrl/⌘ (ou pincement sur pavé tactile) = zoom centré sur le pointeur ; horizontal = défilement.
  useEffect(() => {
    const el = wrapRef.current
    if (!el) return
    const onWheel = (e: WheelEvent) => {
      const { view, duration, onView } = latest.current
      const span = view.end - view.start
      if (e.ctrlKey || e.metaKey) {
        e.preventDefault()
        onView(zoomAt(view, duration, timeAt(e.clientX), Math.exp(-e.deltaY * 0.0025)))
      } else if (span < duration && (e.shiftKey || Math.abs(e.deltaX) > Math.abs(e.deltaY))) {
        e.preventDefault()
        const delta = e.shiftKey ? e.deltaY : e.deltaX
        onView(panBy(view, duration, (delta / el.clientWidth) * span))
      }
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, [])

  // Défilement en bord : seulement si l'on emmène une poignée au-delà de la forme d'onde.
  useEffect(() => {
    if (!drag || drag.kind === 'seek') return
    let frame = 0
    let last = performance.now()
    const tick = (now: number) => {
      const el = wrapRef.current
      const dt = Math.min(0.05, (now - last) / 1000)
      last = now
      if (el) {
        const rect = el.getBoundingClientRect()
        const over = pointerX.current < rect.left ? pointerX.current - rect.left : pointerX.current > rect.right ? pointerX.current - rect.right : 0
        if (over !== 0) {
          const { view, duration, onView } = latest.current
          const span = view.end - view.start
          const speed = Math.max(-1, Math.min(1, over / 120)) * EDGE_SPEED * span
          const next = panBy(view, duration, speed * dt)
          onView(next)
          apply(drag.kind, over < 0 ? next.start : next.end)
        }
      }
      frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [drag])

  useEffect(() => {
    p.onDragChange?.(drag !== null && drag.kind !== 'seek')
  }, [drag]) // eslint-disable-line react-hooks/exhaustive-deps

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    if (e.button !== 0) return
    const handle = (e.target as HTMLElement).closest<HTMLElement>('[data-handle]')
    const kind = (handle?.dataset.handle as Drag['kind'] | undefined) ?? 'seek'
    e.currentTarget.setPointerCapture(e.pointerId)
    pointerX.current = e.clientX
    setDrag({ kind, pointerId: e.pointerId })
    if (kind === 'seek') apply('seek', timeAt(e.clientX))
    handle?.focus()
  }
  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    pointerX.current = e.clientX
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
    const t = Math.min(duration, Math.max(0, next[e.key]))
    apply(kind, t)
    // Au clavier, la vue suit la poignée si elle sort de l'écran.
    p.onView(follow(view, duration, t))
  }

  const x = (t: number) => ((t - view.start) / span) * 100
  const inView = (t: number) => t >= view.start - 1e-6 && t <= view.end + 1e-6
  const frameLeft = Math.max(x(start), 0)
  const frameRight = Math.min(x(end), 100)
  const frameVisible = end > view.start && start < view.end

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
      <div
        className={`wave-frame${inView(start) ? '' : ' is-cut-left'}${inView(end) ? '' : ' is-cut-right'}${frameVisible ? '' : ' is-hidden'}`}
        style={{ left: `${frameLeft}%`, width: `${Math.max(0, frameRight - frameLeft)}%` }}
      >
        {(['start', 'end'] as const).map((kind) => {
          const value = kind === 'start' ? start : end
          return (
            <div
              key={kind}
              className={`wave-handle is-${kind}${inView(value) ? '' : ' is-offscreen'}`}
              data-handle={kind}
              role="slider"
              tabIndex={0}
              aria-label={kind === 'start' ? 'Début de la coupe' : 'Fin de la coupe'}
              aria-valuemin={0}
              aria-valuemax={Math.round(duration * 100) / 100}
              aria-valuenow={Math.round(value * 100) / 100}
              aria-valuetext={formatTime(value)}
              onKeyDown={onHandleKey(kind)}
            >
              <span className="wave-grip" />
            </div>
          )
        })}
      </div>
      {inView(time) ? <div className="wave-playhead" style={{ left: `${x(time)}%` }} /> : null}
      {hover !== null && !drag ? (
        <div className="wave-hover" style={{ left: `${x(hover)}%` }}>
          <span>{formatTime(hover)}</span>
        </div>
      ) : null}
    </div>
  )
}
