import { useEffect, useLayoutEffect, useRef, useState, type PointerEvent } from 'react'
import { formatDuration, formatTime } from '../lib/time'
import { clampView, type View } from '../lib/zoom'
import { MinusIcon, PlusIcon } from './Icons'

type MinimapProps = {
  peaks: number[]
  duration: number
  view: View
  selection: View
  onView: (v: View) => void
}

const MINI_H = 26

/** Vue d'ensemble pendant le zoom : la fenêtre visible se glisse pour se déplacer dans la piste. */
export function Minimap({ peaks, duration, view, selection, onView }: MinimapProps) {
  const wrapRef = useRef<HTMLDivElement>(null)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const [width, setWidth] = useState(0)
  const grab = useRef<{ offset: number; pointerId: number } | null>(null)

  useLayoutEffect(() => {
    const el = wrapRef.current
    if (!el) return
    const ro = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas || !width) return
    const dpr = window.devicePixelRatio || 1
    canvas.width = width * dpr
    canvas.height = MINI_H * dpr
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, width, MINI_H)
    const css = getComputedStyle(canvas)
    const accent = css.getPropertyValue('--accent').trim() || '#0071e3'
    const dim = css.getPropertyValue('--wave-dim').trim() || 'rgba(120,120,128,.35)'
    const max = peaks.reduce((a, v) => Math.max(a, v), 0) || 1
    const n = Math.max(1, Math.floor(width / 2))
    for (let i = 0; i < n; i++) {
      const a = Math.floor((i / n) * peaks.length)
      const b = Math.max(a + 1, Math.floor(((i + 1) / n) * peaks.length))
      let m = 0
      for (let j = a; j < b && j < peaks.length; j++) m = Math.max(m, peaks[j])
      const t = ((i + 0.5) / n) * duration
      const h = Math.max(1, (m / max) * (MINI_H - 4))
      ctx.globalAlpha = t >= selection.start && t <= selection.end ? 0.55 : 1
      ctx.fillStyle = t >= selection.start && t <= selection.end ? accent : dim
      ctx.fillRect(i * 2, (MINI_H - h) / 2, 1.5, h)
    }
  }, [peaks, width, duration, selection.start, selection.end])

  const timeAt = (clientX: number) => {
    const rect = wrapRef.current!.getBoundingClientRect()
    return ((clientX - rect.left) / rect.width) * duration
  }
  const span = view.end - view.start

  const onPointerDown = (e: PointerEvent<HTMLDivElement>) => {
    const t = timeAt(e.clientX)
    e.currentTarget.setPointerCapture(e.pointerId)
    // Clic hors de la fenêtre : on la centre sur ce point, puis on peut la glisser.
    const inside = t >= view.start && t <= view.end
    const offset = inside ? t - view.start : span / 2
    if (!inside) onView(clampView({ start: t - offset, end: t - offset + span }, duration))
    grab.current = { offset, pointerId: e.pointerId }
  }
  const onPointerMove = (e: PointerEvent<HTMLDivElement>) => {
    if (!grab.current || grab.current.pointerId !== e.pointerId) return
    const t = timeAt(e.clientX)
    onView(clampView({ start: t - grab.current.offset, end: t - grab.current.offset + span }, duration))
  }
  const release = () => {
    grab.current = null
  }

  return (
    <div
      ref={wrapRef}
      className="minimap"
      style={{ height: MINI_H }}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={release}
      onPointerCancel={release}
      aria-hidden
    >
      <canvas ref={canvasRef} style={{ width: '100%', height: MINI_H }} />
      <div className="minimap-view" style={{ left: `${(view.start / duration) * 100}%`, width: `${(span / duration) * 100}%` }} />
    </div>
  )
}

type ZoomBarProps = {
  view: View
  duration: number
  zoomed: boolean
  loadingDetail: boolean
  onZoomIn: () => void
  onZoomOut: () => void
  onFitSelection: () => void
  onShowAll: () => void
}

/** Règle sous la forme d'onde : bornes de la vue et commandes de zoom, discrètes. */
export function ZoomBar(p: ZoomBarProps) {
  const label = (t: number) => (p.zoomed ? formatTime(t) : formatDuration(t))
  return (
    <div className="zoombar">
      <span className="zoombar-time">{label(p.view.start)}</span>
      <span className="zoombar-controls">
        {p.loadingDetail ? <span className="spinner is-small" aria-label="Chargement du détail" /> : null}
        <button type="button" className="icon-button is-small" onClick={p.onZoomOut} disabled={!p.zoomed} aria-label="Dézoomer" title="Dézoomer (−)">
          <MinusIcon width={14} height={14} />
        </button>
        <button type="button" className="icon-button is-small" onClick={p.onZoomIn} aria-label="Zoomer" title="Zoomer sur la tête de lecture (+, ou Ctrl + molette)">
          <PlusIcon width={14} height={14} />
        </button>
        <button type="button" className="zoombar-text" onClick={p.onFitSelection} title="Cadrer la sélection (Z)">
          Sélection
        </button>
        {p.zoomed ? (
          <button type="button" className="zoombar-text" onClick={p.onShowAll} title="Toute la piste (Maj+Z)">
            Tout
          </button>
        ) : null}
      </span>
      <span className="zoombar-time">{label(p.view.end)}</span>
    </div>
  )
}
