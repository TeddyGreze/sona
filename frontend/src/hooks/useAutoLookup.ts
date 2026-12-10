import { useCallback, useEffect, useRef } from 'react'
import { getMatches } from '../api'
import { effectiveMeta, effectiveRange, type QueueItem } from '../lib/queue'
import type { Queue } from './useQueue'
import type { ExportSettings } from './useSettings'

const MAX_IN_FLIGHT = 2

/**
 * Cherche les vraies métadonnées dès qu'une piste est prête (deux à la fois au plus ; le serveur
 * espace en plus ses appels vers chaque site). Rien n'est appliqué sans action de l'utilisateur.
 */
export function useAutoLookup(queue: Queue, settings: ExportSettings) {
  const inFlight = useRef(new Set<string>())
  const ctx = useRef({ queue, settings })
  ctx.current = { queue, settings }

  const lookup = useCallback((item: QueueItem) => {
    const { queue, settings } = ctx.current
    if (!item.trackId || !item.state?.duration) return
    inFlight.current.add(item.uid)
    queue.setLookup(item.uid, { status: 'loading', candidates: [] })
    // Les métadonnées d'origine (pas celles d'une correspondance déjà appliquée).
    const meta = item.edits.match ? (item.edits.match.previousMeta ?? item.state.meta) : effectiveMeta(item)
    const range = effectiveRange(item, settings.autoTrim, queue.items.length > 1) ?? { start: 0, end: item.state.duration }
    getMatches(item.trackId, { title: meta?.title ?? '', artist: meta?.artist ?? '', ...range })
      .then(
        (candidates) => ctx.current.queue.setLookup(item.uid, { status: 'done', candidates }),
        (e: Error) => ctx.current.queue.setLookup(item.uid, { status: 'error', candidates: [], error: e.message }),
      )
      .finally(() => inFlight.current.delete(item.uid))
  }, [])

  useEffect(() => {
    const pending = queue.items.filter(
      (i) => i.state?.status === 'ready' && i.trackId && !i.lookup && !inFlight.current.has(i.uid),
    )
    pending.slice(0, Math.max(0, MAX_IN_FLIGHT - inFlight.current.size)).forEach(lookup)
  }, [queue.items, lookup])

  return useCallback(
    (uid: string) => {
      const item = ctx.current.queue.items.find((i) => i.uid === uid)
      if (item) lookup(item)
    },
    [lookup],
  )
}
