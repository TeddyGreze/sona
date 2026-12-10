/** Lien affichable : uniquement http(s). Une URL « javascript: » ou « data: » venue d'une page analysée est ignorée. */
export function safeHttpUrl(url: string | null | undefined): string | null {
  if (!url) return null
  try {
    const parsed = new URL(url)
    return parsed.protocol === 'http:' || parsed.protocol === 'https:' ? url : null
  } catch {
    return null
  }
}
