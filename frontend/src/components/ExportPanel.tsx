import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import { createExport, exportFileUrl, watchExport, type ExportBody } from '../api'
import { effectiveQuality, exportNotes } from '../lib/quality'
import type { ExportState, FormatId, FormatOption, Meta, SourceInfo } from '../types'
import { AlertIcon, CheckIcon, DownloadIcon } from './Icons'

type Props = {
  trackId: string
  formats: FormatOption[]
  source: SourceInfo | undefined
  duration: number
  selection: { start: number; end: number; fadeIn: number; fadeOut: number }
  meta: Meta
  hasCover: boolean
  square: boolean
  onSquare: (square: boolean) => void
}

const STORAGE_KEY = 'musique.export'
type Prefs = { format: FormatId; quality: Record<string, string>; includeCover: boolean }

function loadPrefs(): Prefs {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (raw) return { format: 'mp3', quality: {}, includeCover: true, ...JSON.parse(raw) }
  } catch {
    /* préférences illisibles : valeurs par défaut */
  }
  return { format: 'mp3', quality: {}, includeCover: true }
}

const sizeLabel = (bytes: number) =>
  bytes > 1e6 ? `${(bytes / 1e6).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} Mo` : `${Math.round(bytes / 1e3)} ko`

function triggerDownload(url: string) {
  const a = document.createElement('a')
  a.href = url
  a.download = ''
  document.body.appendChild(a)
  a.click()
  a.remove()
}

export function ExportPanel(p: Props) {
  const [prefs, setPrefs] = useState<Prefs>(loadPrefs)
  const [job, setJob] = useState<{ id: string; state: ExportState } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const stopWatching = useRef<(() => void) | null>(null)

  const format = p.formats.find((f) => f.id === prefs.format) ?? p.formats[0]
  const fades = p.selection.fadeIn > 0 || p.selection.fadeOut > 0
  const requested = prefs.quality[format.id] ?? format.default
  const quality = effectiveQuality(format, requested, fades)
  const trimmed = p.selection.start > 0.01 || p.selection.end < p.duration - 0.01
  const notes = exportNotes({ format, quality, source: p.source, trimmed, fades })

  useEffect(() => {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(prefs))
  }, [prefs])

  // Tout changement de réglage rend le fichier précédent obsolète.
  const signature = JSON.stringify([p.selection, p.meta, format.id, quality, prefs.includeCover, p.square])
  const lastSignature = useRef(signature)
  useEffect(() => {
    if (signature !== lastSignature.current) {
      lastSignature.current = signature
      if (job?.state.status !== 'encoding') {
        setJob(null)
        setError(null)
      }
    }
  }, [signature, job])

  useEffect(() => () => stopWatching.current?.(), [])

  const start = async () => {
    setError(null)
    const body: ExportBody = {
      ...p.selection,
      ...p.meta,
      format: format.id,
      quality,
      squareCover: p.square,
      includeCover: prefs.includeCover && p.hasCover,
    }
    try {
      const { id } = await createExport(p.trackId, body)
      setJob({ id, state: { status: 'encoding', progress: 0, error: null } })
      stopWatching.current?.()
      stopWatching.current = watchExport(
        id,
        (state) => {
          setJob({ id, state })
          if (state.status === 'done') triggerDownload(exportFileUrl(id))
          if (state.status === 'error') setError(state.error)
        },
        (message) => {
          setJob(null)
          setError(message)
        },
      )
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const status = job?.state.status
  const progress = job?.state.progress ?? 0

  return (
    <section className="export" aria-labelledby="export-title">
      <h2 id="export-title" className="section-title">
        Exporter
      </h2>

      <div className="export-grid">
        <div className="field">
          <span className="field-label" id="format-label">
            Format
          </span>
          <div className="segmented" role="radiogroup" aria-labelledby="format-label">
            {p.formats.map((f) => (
              <button
                key={f.id}
                type="button"
                role="radio"
                aria-checked={f.id === format.id}
                className={f.id === format.id ? 'is-selected' : ''}
                onClick={() => setPrefs({ ...prefs, format: f.id })}
              >
                {f.label.replace(' (AAC)', '').replace('Ogg Vorbis', 'Ogg')}
              </button>
            ))}
          </div>
        </div>

        <div className="field">
          <label className="field-label" htmlFor="quality">
            Qualité
          </label>
          <div className="select">
            <select
              id="quality"
              value={quality}
              disabled={format.qualities.length < 2}
              onChange={(e) => setPrefs({ ...prefs, quality: { ...prefs.quality, [format.id]: e.target.value } })}
            >
              {format.qualities.map((q) => (
                <option key={q.id} value={q.id} disabled={q.id === 'original' && fades}>
                  {q.label}
                </option>
              ))}
            </select>
          </div>
        </div>
      </div>

      <AnimatePresence initial={false}>
        {notes.length > 0 ? (
          <motion.ul
            key={notes.join('|')}
            className="notes"
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: 'auto' }}
            exit={{ opacity: 0, height: 0 }}
            transition={{ duration: 0.22, ease: [0.32, 0.72, 0, 1] }}
          >
            {notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </motion.ul>
        ) : null}
      </AnimatePresence>

      <div className="toggles">
        <label className={`switch${!p.hasCover ? ' is-disabled' : ''}`}>
          <input
            type="checkbox"
            role="switch"
            checked={prefs.includeCover && p.hasCover}
            disabled={!p.hasCover}
            onChange={(e) => setPrefs({ ...prefs, includeCover: e.target.checked })}
          />
          <span className="switch-track" aria-hidden />
          {p.hasCover ? 'Intégrer la pochette' : 'Aucune pochette disponible'}
        </label>
        <label className={`switch${!(prefs.includeCover && p.hasCover) ? ' is-disabled' : ''}`}>
          <input
            type="checkbox"
            role="switch"
            checked={p.square}
            disabled={!(prefs.includeCover && p.hasCover)}
            onChange={(e) => p.onSquare(e.target.checked)}
          />
          <span className="switch-track" aria-hidden />
          Recadrer en carré
        </label>
      </div>

      <div className="export-action">
        {status === 'done' && job ? (
          <div className="done" role="status">
            <span className="done-check">
              <CheckIcon width={16} height={16} />
            </span>
            <span className="done-text">
              <strong>{job.state.filename}</strong>
              <span>{job.state.size ? sizeLabel(job.state.size) : ''} dans vos téléchargements</span>
            </span>
            <a className="button is-quiet" href={exportFileUrl(job.id)} download>
              Télécharger à nouveau
            </a>
          </div>
        ) : (
          <button
            type="button"
            className={`button is-primary is-large${status === 'encoding' ? ' is-progress' : ''}`}
            onClick={start}
            disabled={status === 'encoding'}
            style={{ '--progress': `${Math.round(progress * 100)}%` } as React.CSSProperties}
          >
            <span className="button-fill" aria-hidden />
            <span className="button-label">
              {status === 'encoding' ? (
                <>Export en cours… {Math.round(progress * 100)} %</>
              ) : (
                <>
                  <DownloadIcon width={18} height={18} /> Télécharger le {format.label.replace(' (AAC)', '')}
                </>
              )}
            </span>
          </button>
        )}
        {error ? (
          <p className="inline-error" role="alert">
            <AlertIcon width={15} height={15} /> {error}
          </p>
        ) : null}
      </div>
    </section>
  )
}
