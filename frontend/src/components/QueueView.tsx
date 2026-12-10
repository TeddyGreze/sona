import { AnimatePresence, Reorder } from 'motion/react'
import { useEffect, useState } from 'react'
import type { BatchController } from '../hooks/useBatch'
import type { Queue } from '../hooks/useQueue'
import type { ExportSettings } from '../hooks/useSettings'
import { buildBatch } from '../lib/batch'
import { applyMatch, bestSure } from '../lib/match'
import { effectiveRange } from '../lib/queue'
import { BatchPanel } from './BatchPanel'
import { QueueRow } from './QueueRow'

type Props = {
  queue: Queue
  settings: ExportSettings
  onSettings: (patch: Partial<ExportSettings>) => void
  batch: BatchController
}

export function QueueView({ queue, settings, onSettings, batch }: Props) {
  const [confirmClear, setConfirmClear] = useState(false)
  useEffect(() => {
    if (!confirmClear) return
    const t = window.setTimeout(() => setConfirmClear(false), 3000)
    return () => window.clearTimeout(t)
  }, [confirmClear])

  const ready = queue.items.filter((i) => i.state?.status === 'ready').length
  const busy = queue.items.filter((i) => !i.error && i.state && ['queued', 'resolving', 'downloading', 'processing'].includes(i.state.status)).length

  const retryExport = (uid: string) => {
    const item = queue.items.find((i) => i.uid === uid)
    if (!item) return
    const { body } = buildBatch([item], { ...settings, numbered: false })
    if (body) void batch.retry(body, uid)
  }

  return (
    <div className="queue">
      <header className="queue-header">
        <div>
          <h2 className="queue-title">File d’attente</h2>
          <p className="queue-sub">
            {queue.items.length} éléments, {ready} {ready > 1 ? 'prêts' : 'prêt'}
            {busy ? `, ${busy} en cours` : ''}
          </p>
        </div>
        <button
          type="button"
          className={`button is-quiet is-small${confirmClear ? ' is-danger' : ''}`}
          onClick={() => {
            if (confirmClear) {
              batch.cancel()
              batch.reset()
              queue.clear()
            } else setConfirmClear(true)
          }}
        >
          {confirmClear ? 'Confirmer : tout retirer' : 'Vider la file'}
        </button>
      </header>

      <Reorder.Group axis="y" values={queue.items.map((i) => i.uid)} onReorder={queue.setOrder} className="qlist">
        <AnimatePresence initial={false}>
          {queue.items.map((item, index) => (
            <QueueRow
              key={item.uid}
              item={item}
              range={effectiveRange(item, settings.autoTrim, true)}
              exportRow={batch.rows[item.uid]}
              onOpen={() => queue.select(item.uid)}
              onRemove={() => queue.remove(item.uid)}
              onRetry={() => queue.retry(item.uid)}
              onRetryExport={() => retryExport(item.uid)}
              onMove={(delta) => queue.move(item.uid, index + delta)}
            />
          ))}
        </AnimatePresence>
      </Reorder.Group>

      <BatchPanel
        items={queue.items}
        settings={settings}
        onSettings={onSettings}
        batch={batch}
        onApplySure={() => {
          for (const item of queue.items) {
            const sure = !item.edits.match && bestSure(item.lookup)
            if (sure) queue.setEdits(item.uid, applyMatch(item.edits, sure))
          }
        }}
      />
    </div>
  )
}
