import { AnimatePresence, motion } from 'motion/react'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { audioUrl, coverUrl } from '../api'
import { coverProxyUrl, effectiveCover, exportCoverUrl } from '../lib/match'
import { useAccent } from '../hooks/useAccent'
import { useHotkeys } from '../hooks/useHotkeys'
import { usePlayer } from '../hooks/usePlayer'
import type { Edits, Range } from '../lib/queue'
import { formatDuration, formatTime } from '../lib/time'
import type { Meta, Suggestion, TrackState } from '../types'
import { HeadphonesIcon, LoopIcon, PauseIcon, PinIcon, PlayIcon, SparkleIcon } from './Icons'
import { LoadingStrip } from './LoadingStrip'
import { TimeField } from './TimeField'
import { TrackHeader } from './TrackHeader'
import { Waveform } from './Waveform'

export type Selection = Range & { fadeIn: number; fadeOut: number }

type Props = {
  id: string
  state: TrackState
  /** Retouches de la piste (contrôlées par la file). */
  edits: Edits
  /** Coupe par défaut quand la piste n'a pas été retouchée (coupe auto ou morceau entier). */
  defaultRange: Range | null
  square: boolean
  onEdits: (patch: Partial<Edits>) => void
  onOpenPlaylist: (url: string) => void
  onBackdrop: (src: string | null) => void
  footer: (ctx: { selection: Selection; meta: Meta; duration: number }) => ReactNode
  /** Sous le titre (pastille de correspondance). */
  headerExtra?: (ctx: { selection: Selection; meta: Meta; cover: string | null }) => ReactNode
}

const LISTEN_S = 4
const EASE = [0.32, 0.72, 0, 1] as const

export function TrackEditor({ id, state, edits, defaultRange, square, onEdits, onOpenPlaylist, onBackdrop, footer, headerExtra }: Props) {
  const ready = state.status === 'ready'
  const duration = (ready ? state.duration : 0) ?? 0
  const range = edits.range ?? defaultRange ?? { start: 0, end: duration }
  const meta = edits.meta ?? state.meta ?? { title: '', artist: '', album: '' }
  const { fadeIn, fadeOut } = edits
  const [loop, setLoop] = useState(false)
  const setRange = (r: Range) => onEdits({ range: r })

  // Pochette HD d'une correspondance appliquée, sinon celle de la source : même image à l'écran et à l'export.
  const cover = effectiveCover(id || null, edits, ready && !!state.hasCover, state.preview?.thumbnail ?? state.thumbnail ?? null)
  const hd = exportCoverUrl(edits)
  useAccent(hd ? coverProxyUrl(hd) : ready && state.hasCover ? coverUrl(id) : null)
  useEffect(() => onBackdrop(cover), [cover, onBackdrop])

  const bounds = useMemo(() => ({ ...range, fadeIn, fadeOut, loop }), [range.start, range.end, fadeIn, fadeOut, loop]) // eslint-disable-line react-hooks/exhaustive-deps
  const player = usePlayer(ready ? audioUrl(id) : null, bounds)

  const setStart = (t: number) => {
    if (!(t >= 0 && t < range.end - 0.1)) return false
    setRange({ ...range, start: t })
    return true
  }
  const setEnd = (t: number) => {
    if (!(t > range.start + 0.1 && t <= duration + 0.01)) return false
    setRange({ ...range, end: Math.min(t, duration) })
    return true
  }
  const listenStart = () => player.playRange(range.start, Math.min(range.start + LISTEN_S, range.end))
  const listenEnd = () => player.playRange(Math.max(range.end - LISTEN_S, range.start), range.end)

  useHotkeys(
    {
      Space: () => player.toggle(),
      KeyI: () => setStart(player.time),
      KeyO: () => setEnd(player.time),
      KeyL: () => setLoop((v) => !v),
      KeyB: listenStart,
      KeyE: listenEnd,
      ArrowLeft: (e) => player.seek(player.time - (e.shiftKey ? 5 : 1)),
      ArrowRight: (e) => player.seek(player.time + (e.shiftKey ? 5 : 1)),
      Escape: () => player.pause(),
    },
    ready,
  )

  const applySuggestion = (s: Suggestion) => {
    setRange({ start: s.start, end: Math.min(s.end, duration) })
    player.seek(s.start)
  }
  const isActive = (s: Suggestion) => Math.abs(s.start - range.start) < 0.05 && Math.abs(s.end - range.end) < 0.05
  const maxFade = Math.min(10, Math.max(0, (range.end - range.start) / 2))
  // Les deux fondus réunis ne peuvent pas dépasser la sélection (le serveur le refuserait).
  useEffect(() => {
    if (fadeIn > maxFade || fadeOut > maxFade) onEdits({ fadeIn: Math.min(fadeIn, maxFade), fadeOut: Math.min(fadeOut, maxFade) })
  }, [maxFade, fadeIn, fadeOut, onEdits])

  return (
    <div className="editor">
      <TrackHeader
        cover={cover}
        square={square || !!hd}
        meta={meta}
        fallback={state.preview}
        editable={!!state.meta}
        onMeta={(m) => onEdits({ meta: m })}
        platform={state.extractor ?? ''}
        duration={ready ? duration : state.duration}
        source={state.source}
        webpageUrl={state.webpageUrl}
        playlistUrl={state.playlistUrl}
        onOpenPlaylist={onOpenPlaylist}
      >
        {ready && headerExtra ? headerExtra({ selection: { ...range, fadeIn, fadeOut }, meta, cover }) : null}
      </TrackHeader>

      <AnimatePresence mode="wait" initial={false}>
        {!ready ? (
          <motion.div key="loading" exit={{ opacity: 0 }} transition={{ duration: 0.18 }}>
            <LoadingStrip state={state} />
          </motion.div>
        ) : (
          <motion.div
            key="ready"
            className="cutter"
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.35, ease: EASE }}
          >
            {state.suggestions && state.suggestions.length > 0 ? (
              <div className="suggestions" role="group" aria-label="Suggestions de coupe">
                <SparkleIcon className="suggestions-icon" width={15} height={15} />
                {state.suggestions.map((s, i) => (
                  <button
                    key={`${s.kind}-${i}`}
                    type="button"
                    className={`chip${isActive(s) ? ' is-active' : ''}${s.kind === 'chapter' ? ' is-chapter' : ''}`}
                    onClick={() => applySuggestion(s)}
                    title={`${formatTime(s.start)} → ${formatTime(s.end)}`}
                  >
                    {s.label}
                    <span className="chip-range">
                      {formatDuration(s.start)}–{formatDuration(s.end)}
                    </span>
                  </button>
                ))}
                {(range.start > 0.01 || range.end < duration - 0.01) && (
                  <button type="button" className="chip is-reset" onClick={() => setRange({ start: 0, end: duration })}>
                    Tout le morceau
                  </button>
                )}
              </div>
            ) : null}

            <Waveform
              peaks={state.peaks ?? []}
              duration={duration}
              start={range.start}
              end={range.end}
              fadeIn={fadeIn}
              fadeOut={fadeOut}
              time={player.time}
              onRange={(start, end) => setRange({ start, end })}
              onSeek={player.seek}
            />
            <div className="ruler" aria-hidden>
              <span>0:00</span>
              <span>{formatDuration(duration)}</span>
            </div>

            <div className="transport">
              <button
                type="button"
                className="play"
                onClick={player.toggle}
                aria-label={player.playing ? 'Pause' : 'Lecture'}
                title="Lecture / pause (Espace)"
              >
                {player.playing ? <PauseIcon width={20} height={20} /> : <PlayIcon width={20} height={20} />}
              </button>
              <span className="clock" aria-live="off">
                <strong>{formatTime(player.time)}</strong> / {formatDuration(duration)}
              </span>
              <span className="selection-length">
                Sélection <strong>{formatTime(range.end - range.start)}</strong>
              </span>
              <button
                type="button"
                className={`toggle${loop ? ' is-on' : ''}`}
                aria-pressed={loop}
                onClick={() => setLoop((v) => !v)}
                title="Lire la sélection en boucle (L)"
              >
                <LoopIcon width={16} height={16} /> Boucle
              </button>
            </div>

            <div className="cuts">
              <div className="cut">
                <TimeField id="cut-start" label="Début" value={range.start} onCommit={setStart} />
                <button type="button" className="icon-button" onClick={() => setStart(player.time)} title="Placer au curseur (I)" aria-label="Placer le début au curseur">
                  <PinIcon width={16} height={16} />
                </button>
                <button type="button" className="button is-quiet is-small" onClick={listenStart} title="Écouter les premières secondes (B)">
                  <HeadphonesIcon width={15} height={15} /> Écouter le début
                </button>
              </div>
              <div className="cut">
                <TimeField id="cut-end" label="Fin" value={range.end} onCommit={setEnd} />
                <button type="button" className="icon-button" onClick={() => setEnd(player.time)} title="Placer au curseur (O)" aria-label="Placer la fin au curseur">
                  <PinIcon width={16} height={16} />
                </button>
                <button type="button" className="button is-quiet is-small" onClick={listenEnd} title="Écouter les dernières secondes (E)">
                  <HeadphonesIcon width={15} height={15} /> Écouter la fin
                </button>
              </div>
            </div>

            <div className="fades">
              <FadeSlider id="fade-in" label="Fondu d’entrée" value={fadeIn} max={maxFade} onChange={(v) => onEdits({ fadeIn: v })} />
              <FadeSlider id="fade-out" label="Fondu de sortie" value={fadeOut} max={maxFade} onChange={(v) => onEdits({ fadeOut: v })} />
            </div>

            <p className="shortcuts" aria-hidden>
              <kbd>Espace</kbd> lecture <kbd>I</kbd> <kbd>O</kbd> début et fin au curseur <kbd>B</kbd> <kbd>E</kbd> écouter
              début et fin <kbd>L</kbd> boucle
            </p>

            {footer({ selection: { ...range, fadeIn, fadeOut }, meta, duration })}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

function FadeSlider(p: { id: string; label: string; value: number; max: number; onChange: (v: number) => void }) {
  const value = Math.min(p.value, p.max)
  return (
    <div className="fade">
      <label htmlFor={p.id}>{p.label}</label>
      <input
        id={p.id}
        type="range"
        min={0}
        max={Math.max(p.max, 0.1)}
        step={0.1}
        value={value}
        onChange={(e) => p.onChange(Number(e.target.value))}
        style={{ '--fill': `${(value / Math.max(p.max, 0.1)) * 100}%` } as React.CSSProperties}
      />
      <output htmlFor={p.id}>{value > 0 ? `${value.toLocaleString('fr-FR', { minimumFractionDigits: 1 })} s` : 'Aucun'}</output>
    </div>
  )
}
