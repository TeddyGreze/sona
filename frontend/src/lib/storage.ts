/** Première valeur trouvée parmi plusieurs clés : la nouvelle d'abord, puis les anciennes. */
export function readFirst(storage: Pick<Storage, 'getItem'>, keys: string[]): string | null {
  for (const key of keys) {
    const value = storage.getItem(key)
    if (value !== null) return value
  }
  return null
}
