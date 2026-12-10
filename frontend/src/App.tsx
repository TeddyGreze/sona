import { AnimatePresence, LayoutGroup, motion, MotionConfig } from 'motion/react'
import { useCallback, useEffect, useState } from 'react'
import { createTrack, watchTrack } from './api'
import { Backdrop } from './components/Backdrop'
import { ErrorCard } from './components/ErrorCard'
import { WaveGlyph } from './components/Icons'
import { PlaylistPicker } from './components/PlaylistPicker'
import { TrackEditor } from './components/TrackEditor'
import { UrlBar } from './components/UrlBar'
import type { TrackState } from './types'

type Current = { id: string; url: string }
const EASE = [0.32, 0.72, 0, 1] as const

export default function App() {
  const [current, setCurrent] = useState<Current | null>(null)
  const [state, setState] = useState<TrackState | null>(null)
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [backdrop, setBackdrop] = useState<string | null>(null)

  const open = useCallback(async (url: string) => {
    setSubmitError(null)
    setBusy(true)
    try {
      const { id } = await createTrack(url)
      setState(null)
      setBackdrop(null)
      setCurrent({ id, url })
    } catch (e) {
      setSubmitError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }, [])

  useEffect(() => {
    if (!current) return
    return watchTrack(current.id, setState, (message) =>
      setState((s) => ({ ...(s ?? { progress: 0, preview: null }), status: 'error', error: message })),
    )
  }, [current])

  useEffect(() => {
    const title = state?.meta?.title || state?.preview?.title
    document.title = title ? `${title} · Musique` : 'Musique'
  }, [state?.meta?.title, state?.preview?.title])

  const onBackdrop = useCallback((src: string | null) => setBackdrop(src), [])
  const home = !current

  return (
    <MotionConfig reducedMotion="user" transition={{ duration: 0.45, ease: EASE }}>
      <Backdrop src={home ? null : backdrop} />
      <main className={`app${home ? ' is-home' : ''}`}>
        <h1 className="sr-only">Musique : récupérer et découper l’audio d’un lien</h1>
        <LayoutGroup>
          <AnimatePresence initial={false}>
            {home ? (
              <motion.div
                key="glyph"
                className="glyph"
                layout
                initial={{ opacity: 0, scale: 0.9 }}
                animate={{ opacity: 1, scale: 1 }}
                exit={{ opacity: 0, scale: 0.9, transition: { duration: 0.2 } }}
              >
                <WaveGlyph width={56} height={56} />
              </motion.div>
            ) : null}
          </AnimatePresence>
          <motion.div layout className="bar-slot">
            <UrlBar compact={!home} busy={busy} error={submitError} current={current?.url} onSubmit={open} />
          </motion.div>

          <AnimatePresence mode="wait">
            {current && state ? (
              <motion.section
                key={current.id}
                className="sheet"
                initial={{ opacity: 0, y: 24, scale: 0.985 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={{ opacity: 0, y: -8, transition: { duration: 0.2 } }}
              >
                {state.status === 'playlist' ? (
                  <PlaylistPicker title={state.title ?? 'Playlist'} entries={state.entries ?? []} onPick={open} />
                ) : state.status === 'error' ? (
                  <ErrorCard message={state.error ?? 'Erreur inconnue.'} onRetry={() => open(current.url)} />
                ) : (
                  <TrackEditor id={current.id} state={state} onOpen={open} onBackdrop={onBackdrop} />
                )}
              </motion.section>
            ) : null}
          </AnimatePresence>
        </LayoutGroup>
      </main>
    </MotionConfig>
  )
}
