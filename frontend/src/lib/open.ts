import { isModified, type QueueItem } from './queue'
import { canonicalKey } from './urls'

export type OpenDecision =
  | { kind: 'add' }
  | { kind: 'select'; uid: string }
  | { kind: 'replace'; uid: string }
  | { kind: 'add-select' }

/**
 * Ouvrir un résultat de recherche sans jamais perdre de travail : une piste retouchée reste dans la file,
 * une piste seule et intacte est simplement remplacée.
 */
export function openDecision(items: QueueItem[], url: string): OpenDecision {
  const existing = items.find((i) => i.key === canonicalKey(url))
  if (existing) return { kind: 'select', uid: existing.uid }
  if (items.length === 0) return { kind: 'add' }
  if (items.length === 1 && !isModified(items[0])) return { kind: 'replace', uid: items[0].uid }
  return { kind: 'add-select' }
}
