import { Reorder, useDragControls } from 'motion/react'
import type { KeyboardEvent } from 'react'
import type { RowExport } from '../hooks/useBatch'
import { itemStatus } from '../hooks/useQueue'
import { bestSure, effectiveCover } from '../lib/match'
import { effectiveMeta, isModified, type QueueItem, type Range } from '../lib/queue'
import { formatDuration } from '../lib/time'
import { AlertIcon, CheckIcon, ListIcon, ScissorsIcon } from './Icons'

type Props = {
  item: QueueItem
  range: Range | null
  exportRow?: RowExport
  onOpen: () => void
  onRemove: () => void
  onRetry: () => void
  onRetryExport: () => void
  onMove: (delta: number) => void
}

const pct = (v: number) => `${Math.round(v * 100)} %`

function hostOf(url: string) {
  try {
    return new URL(/^https?:/i.test(url) ? url : `https://${url}`).hostname.replace(/^www\./, '')
  } catch {
    return url
  }
}

type Status = { tone: 'muted' | 'busy' | 'ok' | 'error'; label: string; progress?: number; action?: 'retry' | 'retry-export' | 'choose' }

function describe(item: QueueItem, exp?: RowExport): Status {
  if (exp) {
    if (exp.saved?.status === 'writing') return { tone: 'busy', label: 'Enregistrement…' }
    if (exp.saved?.status === 'written') return { tone: 'ok', label: 'Enregistrée' }
    if (exp.saved?.status === 'failed') return { tone: 'error', label: exp.saved.message, action: 'retry-export' }
    switch (exp.status) {
      case 'queued':
        return { tone: 'muted', label: 'En attente d’export' }
      case 'encoding':
        return { tone: 'busy', label: `Conversion ${pct(exp.progress)}`, progress: exp.progress }
      case 'done':
        return { tone: 'ok', label: 'Terminée' }
      case 'error':
        return { tone: 'error', label: exp.error ?? 'Échec de la conversion', action: 'retry-export' }
      case 'cancelled':
        return { tone: 'muted', label: 'Export annulé' }
    }
  }
  const s = item.state
  switch (itemStatus(item)) {
    case 'submitting':
    case 'queued':
      return { tone: 'muted', label: 'En attente' }
    case 'resolving':
      return { tone: 'busy', label: 'Analyse…' }
    case 'downloading':
      return { tone: 'busy', label: `Téléchargement ${pct(s?.progress ?? 0)}`, progress: s?.progress ?? 0 }
    case 'processing':
      return { tone: 'busy', label: 'Préparation…' }
    case 'ready':
      return { tone: 'ok', label: 'Prête' }
    case 'playlist':
      return { tone: 'muted', label: `${s?.entries?.length ?? 0} pistes`, action: 'choose' }
    case 'cancelled':
      return { tone: 'muted', label: 'Annulée', action: 'retry' }
    case 'error':
      return { tone: 'error', label: item.error ?? s?.error ?? 'Erreur', action: 'retry' }
  }
}

export function QueueRow({ item, range, exportRow, onOpen, onRemove, onRetry, onRetryExport, onMove }: Props) {
  const controls = useDragControls()
  const s = item.state
  const meta = effectiveMeta(item)
  const isPlaylist = s?.status === 'playlist'
  const title = isPlaylist ? (s?.title ?? 'Playlist') : meta.title || s?.preview?.title || s?.title || hostOf(item.url)
  const subtitle = isPlaylist ? 'Playlist' : meta.artist || s?.preview?.uploader || s?.uploader || item.url
  const thumb = effectiveCover(item.trackId, item.edits, s?.status === 'ready' && !!s.hasCover, s?.preview?.thumbnail ?? s?.thumbnail ?? null)
  const sure = !item.edits.match && bestSure(item.lookup)
  const duration = s?.status === 'ready' && s.duration ? s.duration : null
  const cut = !!range && duration !== null && (range.start > 0.05 || range.end < duration - 0.05)
  const status = describe(item, exportRow)

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.target !== e.currentTarget) return
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      onOpen()
    } else if (e.altKey && (e.key === 'ArrowUp' || e.key === 'ArrowDown')) {
      e.preventDefault()
      onMove(e.key === 'ArrowUp' ? -1 : 1)
      requestAnimationFrame(() => e.currentTarget?.focus())
    } else if (e.key === 'Delete' || e.key === 'Backspace') {
      e.preventDefault()
      onRemove()
    }
  }

  return (
    <Reorder.Item
      value={item.uid}
      dragListener={false}
      dragControls={controls}
      className={`qrow is-${status.tone}`}
      layout="position"
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, height: 0, transition: { duration: 0.2 } }}
    >
      <span
        className="qrow-handle"
        onPointerDown={(e) => controls.start(e)}
        aria-hidden
        title="Glisser pour réordonner (Alt ↑/↓ au clavier)"
      >
        <span />
      </span>
      <div
        className="qrow-main"
        role="button"
        tabIndex={0}
        onClick={onOpen}
        onKeyDown={onKeyDown}
        aria-label={`${title}, ${status.label}. Entrée pour ouvrir, Alt flèches pour déplacer, Suppr pour retirer.`}
      >
        <span className={`qrow-thumb${isPlaylist ? ' is-playlist' : ''}`}>
          {thumb ? <img src={thumb} alt="" loading="lazy" /> : isPlaylist ? <ListIcon width={18} height={18} /> : null}
        </span>
        <span className="qrow-text">
          <span className="qrow-title">{title}</span>
          <span className="qrow-sub">{subtitle}</span>
        </span>
        <span className="qrow-meta">
          {item.edits.match ? (
            <span className="qrow-info is-applied" title={`Infos ${item.edits.match.candidate.sourceLabel} appliquées`}>
              Infos
            </span>
          ) : sure ? (
            <span className="qrow-info" title={`Correspondance sûre : ${sure.title}, ${sure.album}`}>
              Infos dispo
            </span>
          ) : null}
          {isModified(item) || cut ? (
            <span className="qrow-cut" title="Découpe ou métadonnées modifiées">
              <ScissorsIcon width={13} height={13} />
            </span>
          ) : null}
          {duration !== null ? (
            <span className="qrow-duration">{formatDuration(range ? range.end - range.start : duration)}</span>
          ) : null}
        </span>
        <span className="qrow-status" aria-live="polite">
          {status.tone === 'ok' ? <CheckIcon width={13} height={13} /> : null}
          {status.tone === 'error' ? <AlertIcon width={13} height={13} /> : null}
          <span className="qrow-status-label" title={status.label}>
            {status.label}
          </span>
          {status.progress !== undefined ? (
            <span className="qrow-bar">
              <span style={{ width: pct(status.progress).replace(' ', '') }} />
            </span>
          ) : null}
        </span>
      </div>
      <span className="qrow-actions">
        {status.action === 'retry' || status.action === 'retry-export' ? (
          <button type="button" className="button is-quiet is-small" onClick={status.action === 'retry' ? onRetry : onRetryExport}>
            Réessayer
          </button>
        ) : null}
        {status.action === 'choose' ? (
          <button type="button" className="button is-quiet is-small" onClick={onOpen}>
            Choisir
          </button>
        ) : null}
        <button type="button" className="icon-button is-remove" onClick={onRemove} aria-label={`Retirer ${title}`} title="Retirer">
          <span aria-hidden>×</span>
        </button>
      </span>
    </Reorder.Item>
  )
}
