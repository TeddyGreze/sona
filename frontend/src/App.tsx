import { AnimatePresence, LayoutGroup, motion, MotionConfig } from 'motion/react'
import { useCallback, useEffect, useState } from 'react'
import { Backdrop } from './components/Backdrop'
import { ChevronLeftIcon, ChevronRightIcon, CloseIcon, WaveGlyph } from './components/Icons'
import { QueueView } from './components/QueueView'
import { TrackPane } from './components/TrackPane'
import { UrlBar } from './components/UrlBar'
import { useBatch } from './hooks/useBatch'
import { useQueue } from './hooks/useQueue'
import { useSettings } from './hooks/useSettings'
import { extractUrls } from './lib/urls'

const EASE = [0.32, 0.72, 0, 1] as const

export default function App() {
  const queue = useQueue()
  const batch = useBatch()
  const [settings, updateSettings] = useSettings()
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [backdrop, setBackdrop] = useState<string | null>(null)

  const count = queue.items.length
  const home = count === 0
  const queueMode = count > 1
  const selectedIndex = queue.items.findIndex((i) => i.uid === queue.selected)
  const focused = queueMode ? (selectedIndex >= 0 ? queue.items[selectedIndex] : null) : (queue.items[0] ?? null)

  useEffect(() => {
    if (!notice) return
    const t = window.setTimeout(() => setNotice(null), 4000)
    return () => window.clearTimeout(t)
  }, [notice])

  const submit = useCallback(
    (text: string): boolean => {
      setSubmitError(null)
      const urls = extractUrls(text)
      if (!urls.length) {
        setSubmitError('Aucun lien reconnu dans ce texte.')
        return false
      }
      const { added, skipped } = queue.add(urls)
      if (skipped) {
        setNotice(
          added
            ? `${skipped} ${skipped > 1 ? 'liens déjà dans la file ignorés' : 'lien déjà dans la file ignoré'}.`
            : skipped > 1
              ? 'Ces liens sont déjà dans la file.'
              : 'Ce lien est déjà dans la file.',
        )
      }
      return true
    },
    [queue],
  )

  useEffect(() => {
    const s = focused?.state
    const title = s?.meta?.title || s?.preview?.title
    document.title = queueMode && !focused ? `File (${count}) · Musique` : title ? `${title} · Musique` : 'Musique'
  }, [focused, queueMode, count])

  const onBackdrop = useCallback((src: string | null) => setBackdrop(src), [])
  const view = home ? 'home' : focused ? `item-${focused.uid}` : 'queue'

  return (
    <MotionConfig reducedMotion="user" transition={{ duration: 0.45, ease: EASE }}>
      <Backdrop src={focused ? backdrop : null} />
      <main className={`app${home ? ' is-home' : ''}`}>
        <h1 className="sr-only">Musique : récupérer et découper l’audio de vos liens</h1>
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
            <UrlBar compact={!home} error={submitError} notice={notice} onSubmit={submit} />
          </motion.div>

          <AnimatePresence mode="wait">
            {!home ? (
              <motion.section
                key={view}
                className="sheet"
                initial={{ opacity: 0, y: 18, scale: 0.99 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={{ opacity: 0, y: -6, transition: { duration: 0.16 } }}
              >
                {focused ? (
                  <>
                    {queueMode ? (
                      <nav className="detail-nav" aria-label="Navigation dans la file">
                        <button type="button" className="button is-quiet is-small back" onClick={() => queue.select(null)}>
                          <ChevronLeftIcon width={16} height={16} /> File
                        </button>
                        <span className="detail-pos">
                          {selectedIndex + 1} sur {count}
                        </span>
                        <span className="detail-arrows">
                          <button
                            type="button"
                            className="icon-button"
                            disabled={selectedIndex <= 0}
                            onClick={() => queue.select(queue.items[selectedIndex - 1].uid)}
                            aria-label="Piste précédente"
                          >
                            <ChevronLeftIcon width={16} height={16} />
                          </button>
                          <button
                            type="button"
                            className="icon-button"
                            disabled={selectedIndex >= count - 1}
                            onClick={() => queue.select(queue.items[selectedIndex + 1].uid)}
                            aria-label="Piste suivante"
                          >
                            <ChevronRightIcon width={16} height={16} />
                          </button>
                        </span>
                      </nav>
                    ) : (
                      <button
                        type="button"
                        className="icon-button sheet-close"
                        onClick={queue.clear}
                        aria-label="Fermer et revenir à l’accueil"
                        title="Fermer"
                      >
                        <CloseIcon width={16} height={16} />
                      </button>
                    )}
                    <TrackPane
                      item={focused}
                      queue={queue}
                      queueMode={queueMode}
                      settings={settings}
                      onSettings={updateSettings}
                      onBackdrop={onBackdrop}
                      onNotice={setNotice}
                    />
                  </>
                ) : (
                  <QueueView queue={queue} settings={settings} onSettings={updateSettings} batch={batch} />
                )}
              </motion.section>
            ) : null}
          </AnimatePresence>
        </LayoutGroup>
      </main>
    </MotionConfig>
  )
}
