import type { Candidate, Lookup, Meta } from '../types'
import type { Edits } from './queue'

/** Correspondance appliquée, avec de quoi revenir exactement en arrière. */
export type AppliedMatch = { candidate: Candidate; previousMeta: Meta | null }

export const coverProxyUrl = (url: string) => `/api/covers?url=${encodeURIComponent(url)}`

export function candidateMeta(c: Candidate): Meta {
  return {
    title: c.title,
    artist: c.artist,
    album: c.album,
    year: c.year,
    track: c.track,
    trackTotal: c.trackTotal,
    disc: c.disc,
    genre: c.genre,
    isrc: c.isrc,
  }
}

export function applyMatch(edits: Edits, candidate: Candidate): Edits {
  const previousMeta = edits.match ? edits.match.previousMeta : edits.meta
  return { ...edits, meta: candidateMeta(candidate), match: { candidate, previousMeta } }
}

export function revertMatch(edits: Edits): Edits {
  if (!edits.match) return edits
  return { ...edits, meta: edits.match.previousMeta, match: null }
}

/** Pochette HD de la correspondance pour l'export ; null = miniature d'origine. */
export const exportCoverUrl = (edits: Edits): string | null => edits.match?.candidate.cover ?? null

/** Image affichée : pochette HD (via le serveur local), sinon pochette de la source, sinon miniature distante. */
export function effectiveCover(trackId: string | null, edits: Edits, hasCover: boolean, thumbnail: string | null): string | null {
  const hd = exportCoverUrl(edits)
  if (hd) return coverProxyUrl(hd)
  if (hasCover && trackId) return `/api/tracks/${trackId}/cover`
  return thumbnail
}

export const bestSure = (lookup: Lookup | undefined): Candidate | null => {
  const top = lookup?.candidates[0]
  return top && top.confidence === 'sure' ? top : null
}

export type DiffRow = { label: string; before: string; after: string; changed: boolean }

const trackText = (n?: number | null, total?: number | null) => (n ? (total ? `${n} / ${total}` : String(n)) : '')

export function metaDiff(current: Meta, c: Candidate): DiffRow[] {
  const rows: [string, string, string][] = [
    ['Titre', current.title, c.title],
    ['Artiste', current.artist, c.artist],
    ['Album', current.album, c.album],
    ['Année', current.year ?? '', c.year],
    ['Piste', trackText(current.track, current.trackTotal), trackText(c.track, c.trackTotal)],
    ['Genre', current.genre ?? '', c.genre],
  ]
  return rows
    .filter(([, before, after]) => before || after)
    .map(([label, before, after]) => ({ label, before, after, changed: before.trim() !== after.trim() }))
}
