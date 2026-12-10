import { useCallback } from 'react'
import type { ExportSettings } from '../hooks/useSettings'
import type { Queue } from '../hooks/useQueue'
import { autoRange, type QueueItem } from '../lib/queue'
import { canonicalKey } from '../lib/urls'
import type { TrackState } from '../types'
import { ErrorCard } from './ErrorCard'
import { ExportPanel } from './ExportPanel'
import { PlaylistPicker } from './PlaylistPicker'
import { TrackEditor } from './TrackEditor'

type Props = {
  item: QueueItem
  queue: Queue
  queueMode: boolean
  settings: ExportSettings
  onSettings: (patch: Partial<ExportSettings>) => void
  onBackdrop: (src: string | null) => void
  onNotice: (message: string) => void
}

const WAITING: TrackState = { status: 'queued', progress: 0, error: null, preview: null }

/** Ce qu'on affiche pour un élément de la file : éditeur, choix dans une playlist ou erreur. */
export function TrackPane({ item, queue, queueMode, settings, onSettings, onBackdrop, onNotice }: Props) {
  const state = item.state ?? WAITING
  const keys = new Set(queue.items.map((i) => i.key))
  const inQueue = (url: string) => keys.has(canonicalKey(url))
  const onEdits = useCallback((patch: Parameters<Queue['setEdits']>[1]) => queue.setEdits(item.uid, patch), [queue, item.uid])

  if (item.error || state.status === 'error' || state.status === 'cancelled') {
    return (
      <ErrorCard
        message={item.error ?? state.error ?? 'Préparation annulée.'}
        onRetry={() => queue.retry(item.uid)}
        onRemove={() => queue.remove(item.uid)}
      />
    )
  }

  if (state.status === 'playlist') {
    return (
      <PlaylistPicker
        title={state.title ?? 'Playlist'}
        entries={state.entries ?? []}
        isMix={state.isMix}
        inQueue={inQueue}
        onAdd={(urls) => {
          const { skipped } = queue.expandPlaylist(item.uid, urls)
          if (skipped) onNotice(`${skipped} ${skipped > 1 ? 'pistes déjà présentes ignorées' : 'piste déjà présente ignorée'}.`)
        }}
      />
    )
  }

  return (
    <TrackEditor
      key={item.uid}
      id={item.trackId ?? ''}
      state={state}
      edits={item.edits}
      defaultRange={autoRange(item.state, queueMode ? settings.autoTrim : 'none')}
      square={settings.square}
      onEdits={onEdits}
      onOpenPlaylist={(url) => {
        const { added } = queue.add([url], { playlist: true })
        if (!added) onNotice('Cette playlist est déjà dans la file.')
      }}
      onBackdrop={onBackdrop}
      footer={({ selection, meta, duration }) => (
        <ExportPanel
          trackId={item.trackId ?? ''}
          formats={state.formats ?? []}
          source={state.source}
          duration={duration}
          selection={selection}
          meta={meta}
          hasCover={!!state.hasCover}
          settings={settings}
          onSettings={onSettings}
          compact={queueMode}
        />
      )}
    />
  )
}
