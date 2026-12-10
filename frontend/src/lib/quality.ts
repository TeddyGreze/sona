import type { FormatOption, SourceInfo } from '../types'

export const ORIGINAL = 'original'

export type Loudness = 'off' | 'replaygain' | 'normalize'

/** La qualité réellement utilisable : « original » est impossible quand l'audio doit être ré-encodé
 * (fondus, normalisation : passez `reencode = true`). */
export function effectiveQuality(format: FormatOption, requested: string, reencode: boolean): string {
  const ids = format.qualities.map((q) => q.id)
  let id = ids.includes(requested) ? requested : format.default
  if (id === ORIGINAL && reencode) id = ids.find((q) => q !== ORIGINAL) ?? id
  return id
}

type NotesInput = {
  format: FormatOption
  quality: string
  source: SourceInfo | undefined
  trimmed: boolean
  fades: boolean
  loudness?: Loudness
}

/** Phrases honnêtes affichées sous le choix de qualité. */
export function exportNotes({ format, quality, source, trimmed, fades, loudness = 'off' }: NotesInput): string[] {
  const notes: string[] = []
  if (format.note) notes.push(format.note)
  if (quality === ORIGINAL && trimmed) {
    notes.push('Sans ré-encodage, la coupe se cale sur les trames audio (précision d’environ 20 ms).')
  }
  const reencodes = fades || loudness === 'normalize'
  if (reencodes && format.qualities.some((q) => q.id === ORIGINAL) && quality !== ORIGINAL) {
    const why = fades && loudness === 'normalize' ? 'Les fondus et la normalisation imposent' : fades ? 'Les fondus imposent' : 'La normalisation impose'
    notes.push(`${why} un ré-encodage : l’option « Original » est désactivée.`)
  }
  if (loudness === 'normalize') {
    notes.push('Volume ramené à -14 LUFS comme sur les plateformes de streaming, par un simple gain : la dynamique reste intacte et les crêtes sous -1 dBTP.')
  } else if (loudness === 'replaygain') {
    const byFormat: Record<string, string> = {
      mp3: 'Tags ReplayGain et Sound Check : le volume s’ajuste à la lecture, y compris dans Apple Music et sur iPhone.',
      m4a: 'Tags ReplayGain et Sound Check : le volume s’ajuste à la lecture, y compris dans Apple Music et sur iPhone.',
      opus: 'Tag R128 (référence -23 LUFS) : le volume s’ajuste dans les lecteurs Opus, sans ré-encodage.',
      ogg: 'Tags ReplayGain : le volume s’ajuste dans les lecteurs compatibles, sans ré-encodage.',
      flac: 'Tags ReplayGain : le volume s’ajuste dans les lecteurs compatibles, sans ré-encodage.',
      wav: 'Les tags de volume ne sont pas pris en charge en WAV : choisissez « Normaliser » ou un autre format.',
    }
    notes.push(byFormat[format.id] ?? '')
  }
  const kbps = Number(quality)
  const sourceKbps = source ? Math.round(source.bitrate / 1000) : 0
  if (!format.lossless && Number.isFinite(kbps) && sourceKbps > 0 && kbps > sourceKbps * 1.15) {
    notes.push(`Au-delà de la source (${sourceKbps} kb/s) : aucun gain audible, seulement un fichier plus lourd.`)
  }
  return notes
}
