import { AnimatePresence, LayoutGroup, motion, MotionConfig } from 'motion/react'
import { useCallback, useEffect, useMemo, useState } from 'react'
import type { SearchResult } from './api'
import { Backdrop } from './components/Backdrop'
import { ChevronLeftIcon, ChevronRightIcon, CloseIcon, GearIcon, WaveGlyph } from './components/Icons'
import { QueueView } from './components/QueueView'
import { SearchResults } from './components/SearchResults'
import { SettingsDialog } from './components/SettingsDialog'
import { TrackPane } from './components/TrackPane'
import { UrlBar } from './components/UrlBar'
import { useAutoLookup } from './hooks/useAutoLookup'
import { useBatch } from './hooks/useBatch'
import { useQueue } from './hooks/useQueue'
import { useSearch } from './hooks/useSearch'
import { useSettings } from './hooks/useSettings'
import { openDecision } from './lib/open'
import { canonicalKey, extractUrls } from './lib/urls'

const EASE = [0.32, 0.72, 0, 1] as const

export default function App() {
  const queue = useQueue()
  const batch = useBatch()
  const [settings, updateSettings] = useSettings()
  const [submitError, setSubmitError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [backdrop, setBackdrop] = useState<string | null>(null)
  const [barReset, setBarReset] = useState(0)
  const search = useSearch()
  const [settingsOpen, setSettingsOpen] = useState(false)
  const relookup = useAutoLookup(queue, settings)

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
        // Du texte sans lien : c'est une recherche. Le champ garde la requête.
        search.run(text)
        return false
      }
      search.close()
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
    [queue, search],
  )

  const queuedKeys = useMemo(() => new Set(queue.items.map((i) => i.key)), [queue.items])
  const inQueue = useCallback((url: string) => queuedKeys.has(canonicalKey(url)), [queuedKeys])

  const openResult = (r: SearchResult) => {
    const decision = openDecision(queue.items, r.url)
    if (decision.kind === 'select') queue.select(decision.uid)
    else if (decision.kind === 'add') queue.add([r.url])
    else if (decision.kind === 'replace') {
      queue.remove(decision.uid)
      queue.add([r.url])
    } else {
      const { uids } = queue.add([r.url])
      if (uids[0]) queue.select(uids[0])
      if (queue.items.length === 1) setNotice('Votre piste retouchée reste dans la file.')
    }
    search.close()
    setBarReset((n) => n + 1)
  }

  const addResult = (r: SearchResult) => {
    const { added } = queue.add([r.url])
    setNotice(added ? `« ${r.title} » ajouté à la file.` : 'Déjà dans la file.')
  }

  // Un clic hors de la barre et des résultats les referme.
  useEffect(() => {
    if (!search.open) return
    const close = search.close
    const onDown = (e: PointerEvent) => {
      const target = e.target as HTMLElement
      if (!target.closest('.search-panel, .urlbar')) close()
    }
    document.addEventListener('pointerdown', onDown)
    return () => document.removeEventListener('pointerdown', onDown)
  }, [search.open, search.close])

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
      <button type="button" className="settings-trigger" onClick={() => setSettingsOpen(true)} aria-label="Réglages" title="Réglages">
        <GearIcon width={18} height={18} />
      </button>
      <SettingsDialog
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        queueBusy={count > 0}
        onRestarted={() => {
          batch.reset()
          queue.retryAll()
        }}
      />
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
            <UrlBar
              key={barReset}
              compact={!home}
              error={submitError}
              notice={notice}
              searching={search.loading}
              onEscape={search.close}
              quiet={search.open}
              onSubmit={submit}
            />
          </motion.div>

          <AnimatePresence>
            {search.open ? (
              <SearchResults search={search} inQueue={inQueue} onOpen={openResult} onAdd={addResult} onClose={search.close} />
            ) : null}
          </AnimatePresence>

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
                      onLookup={relookup}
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
