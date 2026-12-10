import type { Lookup, Meta, TrackState } from '../types'
import type { History } from './history'
import type { AppliedMatch } from './match'
import { canonicalKey } from './urls'

export type Range = { start: number; end: number }
export type AutoTrim = 'none' | 'silence' | 'smart'

export type Edits = {
  /** null : pas retouchée, la coupe automatique s'applique. */
  range: Range | null
  fadeIn: number
  fadeOut: number
  /** null : métadonnées suggérées par le serveur. */
  meta: Meta | null
  /** Correspondance appliquée (métadonnées + pochette HD), annulable. */
  match: AppliedMatch | null
}

export type QueueItem = {
  uid: string
  key: string
  url: string
  asPlaylist: boolean
  trackId: string | null
  state: TrackState | null
  /** Erreur de soumission ou de connexion (avant ou hors du flux d'état serveur). */
  error: string | null
  edits: Edits
  /** Recherche de correspondances (non conservée au rechargement). */
  lookup?: Lookup
  /** Annuler/Rétablir (non conservé au rechargement). */
  history?: History
}

const uid = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`)

export function newItem(url: string, asPlaylist = false): QueueItem {
  return {
    uid: uid(),
    key: canonicalKey(url, asPlaylist),
    url,
    asPlaylist,
    trackId: null,
    state: null,
    error: null,
    edits: { range: null, fadeIn: 0, fadeOut: 0, meta: null, match: null },
  }
}

/** Coupe proposée automatiquement à une piste prête. */
export function autoRange(state: TrackState | null, mode: AutoTrim): Range | null {
  if (!state || state.status !== 'ready' || !state.duration) return null
  const full = { start: 0, end: state.duration }
  if (mode === 'none') return full
  const find = (kind: string) => state.suggestions?.find((s) => s.kind === kind)
  const pick = mode === 'smart' ? (find('sponsorblock') ?? find('silence')) : find('silence')
  return pick ? { start: pick.start, end: Math.min(pick.end, state.duration) } : full
}

/** La coupe qui sera exportée : manuelle si retouchée, sinon automatique (en mode file uniquement). */
export function effectiveRange(item: QueueItem, mode: AutoTrim, queueMode: boolean): Range | null {
  return item.edits.range ?? autoRange(item.state, queueMode ? mode : 'none')
}

export function effectiveMeta(item: QueueItem): Meta {
  return item.edits.meta ?? item.state?.meta ?? { title: '', artist: '', album: '' }
}

export function isModified(item: QueueItem): boolean {
  const e = item.edits
  return e.range !== null || e.fadeIn > 0 || e.fadeOut > 0 || e.meta !== null || e.match !== null
}

export function moveItem<T>(list: T[], from: number, to: number): T[] {
  const target = Math.max(0, Math.min(list.length - 1, to))
  if (from === target || from < 0 || from >= list.length) return list.slice()
  const next = list.slice()
  const [moved] = next.splice(from, 1)
  next.splice(target, 0, moved)
  return next
}
