import type { FormatOption, SourceInfo } from '../types'

export const ORIGINAL = 'original'

/** La qualité réellement utilisable : « original » est impossible avec des fondus. */
export function effectiveQuality(format: FormatOption, requested: string, fades: boolean): string {
  const ids = format.qualities.map((q) => q.id)
  let id = ids.includes(requested) ? requested : format.default
  if (id === ORIGINAL && fades) id = ids.find((q) => q !== ORIGINAL) ?? id
  return id
}

type NotesInput = {
  format: FormatOption
  quality: string
  source: SourceInfo | undefined
  trimmed: boolean
  fades: boolean
}

/** Phrases honnêtes affichées sous le choix de qualité. */
export function exportNotes({ format, quality, source, trimmed, fades }: NotesInput): string[] {
  const notes: string[] = []
  if (format.note) notes.push(format.note)
  if (quality === ORIGINAL && trimmed) {
    notes.push('Sans ré-encodage, la coupe se cale sur les trames audio (précision d’environ 20 ms).')
  }
  if (fades && format.qualities.some((q) => q.id === ORIGINAL) && quality !== ORIGINAL) {
    notes.push('Les fondus imposent un ré-encodage : l’option « Original » est désactivée.')
  }
  const kbps = Number(quality)
  const sourceKbps = source ? Math.round(source.bitrate / 1000) : 0
  if (!format.lossless && Number.isFinite(kbps) && sourceKbps > 0 && kbps > sourceKbps * 1.15) {
    notes.push(`Au-delà de la source (${sourceKbps} kb/s) : aucun gain audible, seulement un fichier plus lourd.`)
  }
  return notes
}
