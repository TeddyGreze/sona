import type { BatchBody } from '../api'
import type { ExportSettings } from '../hooks/useSettings'
import type { FormatId, Quality } from '../types'
import { exportCoverUrl } from './match'
import { effectiveMeta, effectiveRange, type QueueItem } from './queue'

const ORIGINAL = 'original'

/** Qualités proposées pour un lot : l'union des qualités des pistes prêtes, « Original » étiqueté honnêtement. */
export function batchQualities(items: QueueItem[], format: FormatId): { options: Quality[]; defaultId: string } {
  const formats = items
    .filter((i) => i.state?.status === 'ready')
    .map((i) => i.state?.formats?.find((f) => f.id === format))
    .filter((f) => !!f)
  const encoded = new Map<string, Quality>()
  let anyOriginal = false
  let fallback = ''
  for (const f of formats) {
    for (const q of f.qualities) {
      if (q.id === ORIGINAL) anyOriginal = true
      else if (!encoded.has(q.id)) encoded.set(q.id, q)
    }
    if (f.default !== ORIGINAL) fallback = f.default
  }
  const list = [...encoded.values()]
  fallback ||= list[0]?.id ?? ''
  const fallbackLabel = encoded.get(fallback)?.label ?? fallback
  const allOriginal = formats.length > 0 && formats.every((f) => f.qualities.some((q) => q.id === ORIGINAL))
  const options = anyOriginal
    ? [{ id: ORIGINAL, label: allOriginal ? 'Original, sans ré-encodage' : `Original si possible, sinon ${fallbackLabel}` }, ...list]
    : list
  return { options, defaultId: anyOriginal ? ORIGINAL : fallback }
}

/** Corps de la requête d'export pour les pistes prêtes de la file, dans l'ordre affiché. */
export function buildBatch(items: QueueItem[], settings: ExportSettings) {
  const readyItems = items.filter((i) => i.state?.status === 'ready' && i.trackId)
  const failed = items.filter((i) => i.error || ['error', 'cancelled'].includes(i.state?.status ?? '')).length
  const pending = items.length - readyItems.length - failed - items.filter((i) => i.state?.status === 'playlist').length
  if (!readyItems.length) return { body: null, uids: [] as string[], pending, failed }

  const { defaultId } = batchQualities(readyItems, settings.format)
  const body: BatchBody = {
    items: readyItems.map((i) => {
      const range = effectiveRange(i, settings.autoTrim, true)!
      return {
        trackId: i.trackId!,
        ...range,
        fadeIn: i.edits.fadeIn,
        fadeOut: i.edits.fadeOut,
        ...effectiveMeta(i),
        coverUrl: exportCoverUrl(i.edits),
      }
    }),
    format: settings.format,
    quality: settings.quality[settings.format] ?? defaultId,
    squareCover: settings.square,
    includeCover: settings.includeCover,
    numbered: settings.numbered,
    lyrics: settings.lyrics,
    loudness: settings.loudness,
  }
  return { body, uids: readyItems.map((i) => i.uid), pending, failed }
}
