import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useRef, useState } from 'react'
import { createExport, exportFileUrl, exportLrcUrl, watchExport, type ExportBody } from '../api'
import type { ExportSettings, LyricsMode } from '../hooks/useSettings'
import { deliverFile } from '../lib/deliver'
import { isDesktop } from '../lib/desktop'
import { DownloadLink } from './DownloadLink'
import { effectiveQuality, exportNotes, type Loudness } from '../lib/quality'
import type { ExportState, FormatOption, LoudnessResult, Meta, SourceInfo } from '../types'
import { AlertIcon, CheckIcon, DownloadIcon } from './Icons'

type Props = {
  trackId: string
  formats: FormatOption[]
  source: SourceInfo | undefined
  duration: number
  selection: { start: number; end: number; fadeIn: number; fadeOut: number }
  meta: Meta
  hasCover: boolean
  /** Pochette HD d'une correspondance appliquée (sinon la miniature de la source). */
  coverUrl: string | null
  settings: ExportSettings
  onSettings: (patch: Partial<ExportSettings>) => void
  /** Dans la file : les réglages sont ceux du lot, on n'affiche qu'un résumé et l'export de cette piste seule. */
  compact?: boolean
}

export const sizeLabel = (bytes: number) =>
  bytes > 1e6 ? `${(bytes / 1e6).toLocaleString('fr-FR', { maximumFractionDigits: 1 })} Mo` : `${Math.round(bytes / 1e3)} ko`

export const shortFormatLabel = (f: FormatOption) => f.label.replace(' (AAC)', '').replace('Ogg Vorbis', 'Ogg')

const lrcName = (filename?: string) => (filename ?? 'paroles').replace(/\.[^.]+$/, '') + '.lrc'

export function ExportPanel(p: Props) {
  const { settings } = p
  const [job, setJob] = useState<{ id: string; state: ExportState } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const stopWatching = useRef<(() => void) | null>(null)
  // Application de bureau : nom écrit par la boîte « Enregistrer » (null : boîte fermée sans enregistrer).
  const [savedName, setSavedName] = useState<string | null>(null)
  const delivered = useRef(new Set<string>())

  const format = p.formats.find((f) => f.id === settings.format) ?? p.formats[0]
  const fades = p.selection.fadeIn > 0 || p.selection.fadeOut > 0
  const requested = settings.quality[format.id] ?? format.default
  const reencode = fades || settings.loudness === 'normalize'
  const quality = effectiveQuality(format, requested, reencode)
  const qualityLabel = format.qualities.find((q) => q.id === quality)?.label ?? quality
  const trimmed = p.selection.start > 0.01 || p.selection.end < p.duration - 0.01
  const notes = exportNotes({ format, quality, source: p.source, trimmed, fades, loudness: settings.loudness })
  const hasAnyCover = p.hasCover || !!p.coverUrl
  const includeCover = settings.includeCover && hasAnyCover

  // Tout changement de réglage rend le fichier précédent obsolète.
  const signature = JSON.stringify([p.selection, p.meta, format.id, quality, includeCover, settings.square, p.coverUrl, settings.lyrics, settings.loudness])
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
      squareCover: settings.square,
      includeCover,
      coverUrl: p.coverUrl,
      lyrics: settings.lyrics,
      loudness: settings.loudness,
    }
    try {
      const { id } = await createExport(p.trackId, body)
      setJob({ id, state: { status: 'encoding', progress: 0, error: null } })
      setSavedName(null)
      stopWatching.current?.()
      stopWatching.current = watchExport(
        id,
        (state) => {
          setJob({ id, state })
          if (state.status === 'done' && !delivered.current.has(id)) {
            delivered.current.add(id)
            deliverFile({ kind: 'export', id, name: state.filename ?? 'export', url: exportFileUrl(id) }).then(
              (name) => name !== undefined && setSavedName(name),
              (e: Error) => setError(String(e.message ?? e)),
            )
          }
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

  const action = (
    <div className="export-action">
      {status === 'done' && job ? (
        <div className="done" role="status">
          <span className="done-check">
            <CheckIcon width={16} height={16} />
          </span>
          <span className="done-text">
            <strong>{job.state.filename}</strong>
            <span>
              {job.state.size ? sizeLabel(job.state.size) : ''}{' '}
              {!isDesktop() ? 'dans vos téléchargements' : savedName ? 'enregistré' : 'pas encore enregistré'}
              {job.state.lyrics === 'synced' ? ', paroles synchronisées incluses' : job.state.lyrics === 'plain' ? ', paroles incluses' : ''}
              {loudnessLabel(job.state.loudness)}
            </span>
          </span>
          {job.state.lrc ? (
            // Second fichier : déclenché par un clic, donc jamais bloqué par le navigateur.
            <DownloadLink file={{ kind: 'exportLrc', id: job.id, name: lrcName(job.state.filename), url: exportLrcUrl(job.id) }} onError={setError}>
              Paroles (.lrc)
            </DownloadLink>
          ) : null}
          <DownloadLink
            file={{ kind: 'export', id: job.id, name: job.state.filename ?? 'export', url: exportFileUrl(job.id) }}
            onError={setError}
          >
            {isDesktop() ? 'Enregistrer…' : 'Télécharger à nouveau'}
          </DownloadLink>
        </div>
      ) : (
        <button
          type="button"
          className={`button ${p.compact ? 'is-secondary' : 'is-primary is-large'}${status === 'encoding' ? ' is-progress' : ''}`}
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
                <DownloadIcon width={18} height={18} />
                {isDesktop()
                  ? p.compact ? 'Enregistrer cette piste seule…' : `Enregistrer le ${shortFormatLabel(format)}…`
                  : p.compact ? 'Télécharger cette piste seule' : `Télécharger le ${shortFormatLabel(format)}`}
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
  )

  if (p.compact) {
    return (
      <section className="export is-compact" aria-label="Export de cette piste">
        <p className="export-summary">
          Exportée avec les réglages du lot :{' '}
          <strong>
            {shortFormatLabel(format)}, {qualityLabel}
          </strong>
          {includeCover ? (p.coverUrl ? ', pochette HD' : settings.square ? ', pochette carrée' : ', pochette') : ''}
          {settings.lyrics !== 'off' ? (settings.lyrics === 'lrc' ? ', paroles et .lrc' : ', paroles') : ''}
          {settings.loudness === 'normalize' ? ', normalisé à -14 LUFS' : settings.loudness === 'replaygain' ? ', tags de volume' : ''}.
        </p>
        {action}
      </section>
    )
  }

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
                onClick={() => p.onSettings({ format: f.id })}
              >
                {shortFormatLabel(f)}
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
              onChange={(e) => p.onSettings({ quality: { ...settings.quality, [format.id]: e.target.value } })}
            >
              {format.qualities.map((q) => (
                <option key={q.id} value={q.id} disabled={q.id === 'original' && reencode}>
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
        <Switch
          checked={includeCover}
          disabled={!hasAnyCover}
          onChange={(v) => p.onSettings({ includeCover: v })}
          label={hasAnyCover ? (p.coverUrl ? 'Intégrer la pochette HD' : 'Intégrer la pochette') : 'Aucune pochette disponible'}
        />
        {p.coverUrl ? null : (
          <Switch checked={settings.square} disabled={!includeCover} onChange={(v) => p.onSettings({ square: v })} label="Recadrer en carré" />
        )}
      </div>
      <LyricsSelect value={settings.lyrics} onChange={(lyrics) => p.onSettings({ lyrics })} />
      <LoudnessSelect value={settings.loudness} onChange={(loudness) => p.onSettings({ loudness })} />

      {action}
    </section>
  )
}

/** Résultat du volume homogène, en une courte proposition (ou l'explication d'un repli). */
export function loudnessLabel(info: LoudnessResult | null | undefined): string {
  if (!info) return ''
  const fr = (n: number) => n.toLocaleString('fr-FR', { maximumFractionDigits: 1, minimumFractionDigits: 1 })
  if (!info.applied) return `. ${info.note ?? 'Volume laissé tel quel.'}`
  if (info.mode === 'normalize') return `, volume normalisé${info.lufs !== undefined ? ` (${fr(info.lufs)} LUFS)` : ''}${info.note ? `. ${info.note}` : ''}`
  return `, ReplayGain ${info.gainDb !== undefined ? `${info.gainDb > 0 ? '+' : ''}${fr(info.gainDb)} dB` : ''}`
}

export function LoudnessSelect({ value, onChange }: { value: Loudness; onChange: (v: Loudness) => void }) {
  return (
    <div className="field is-inline">
      <label className="field-label" htmlFor="loudness-mode">
        Volume homogène
      </label>
      <div className="select is-small">
        <select id="loudness-mode" value={value} onChange={(e) => onChange(e.target.value as Loudness)}>
          <option value="off">Non</option>
          <option value="replaygain">Tags de volume (sans ré-encodage)</option>
          <option value="normalize">Normaliser à -14 LUFS</option>
        </select>
      </div>
    </div>
  )
}

export function LyricsSelect({ value, onChange }: { value: LyricsMode; onChange: (v: LyricsMode) => void }) {
  return (
    <div className="field is-inline">
      <label className="field-label" htmlFor="lyrics-mode">
        Paroles
      </label>
      <div className="select is-small">
        <select id="lyrics-mode" value={value} onChange={(e) => onChange(e.target.value as LyricsMode)}>
          <option value="embed">Intégrées au fichier</option>
          <option value="lrc">Intégrées + fichier .lrc</option>
          <option value="off">Aucune</option>
        </select>
      </div>
    </div>
  )
}

export function Switch(p: { checked: boolean; disabled?: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <label className={`switch${p.disabled ? ' is-disabled' : ''}`}>
      <input type="checkbox" role="switch" checked={p.checked} disabled={p.disabled} onChange={(e) => p.onChange(e.target.checked)} />
      <span className="switch-track" aria-hidden />
      {p.label}
    </label>
  )
}
