import type { Edits } from './queue'

/** Historique Annuler/Rétablir d'une piste. */
export type History = { past: Edits[]; future: Edits[]; lastKey: string | null; lastAt: number }

export const LIMIT = 100
/** Deux modifications de même nature à moins d'une seconde d'écart forment une seule étape. */
export const COALESCE_MS = 1000

export const emptyHistory = (): History => ({ past: [], future: [], lastKey: null, lastAt: 0 })

/**
 * Enregistre l'état `before` (celui d'avant la modification).
 * `key` : 'push' crée toujours une étape ; 'drag-<n>' regroupe tout un glissement de poignée, quelle
 * que soit sa durée ; une autre clé ('range', 'fades-in', 'meta'…) regroupe les modifications
 * continues rapprochées (flèches du clavier, curseur, saisie d'un titre).
 */
export function record(h: History, before: Edits, key: string, now: number): History {
  const sameGesture = key.startsWith('drag-') || now - h.lastAt < COALESCE_MS
  const coalesce = key !== 'push' && h.lastKey === key && sameGesture && h.past.length > 0
  return {
    past: coalesce ? h.past : [...h.past, before].slice(-LIMIT),
    future: [],
    lastKey: key,
    lastAt: now,
  }
}

export function undo(h: History, current: Edits): { history: History; edits: Edits } | null {
  if (!h.past.length) return null
  const edits = h.past[h.past.length - 1]
  return { edits, history: { past: h.past.slice(0, -1), future: [current, ...h.future], lastKey: null, lastAt: 0 } }
}

export function redo(h: History, current: Edits): { history: History; edits: Edits } | null {
  if (!h.future.length) return null
  const [edits, ...future] = h.future
  return { edits, history: { past: [...h.past, current].slice(-LIMIT), future, lastKey: null, lastAt: 0 } }
}
