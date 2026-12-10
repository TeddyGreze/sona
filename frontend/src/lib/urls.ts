const URL_TOKEN = /^(https?:\/\/)?([\w-]+\.)+[a-z]{2,}(:\d+)?(\/\S*)?$/i
const TRACKING = /^(utm_\w+|si|feature|fbclid|gclid|igshid|ref|ref_src|t|start)$/i
const YT_HOSTS = new Set(['youtube.com', 'm.youtube.com', 'music.youtube.com', 'youtu.be', 'youtube-nocookie.com'])

/** Tous les liens d'un texte collé (lignes, espaces, virgules, points-virgules). */
export function extractUrls(text: string): string[] {
  return text
    .split(/[\s,;]+/)
    .map((t) => t.replace(/^[(<["'«]+/, '').replace(/[)\].>"'»!?:]+$/, ''))
    .filter((t) => URL_TOKEN.test(t))
}

function parse(url: string): URL | null {
  try {
    return new URL(/^https?:\/\//i.test(url) ? url : `https://${url}`)
  } catch {
    return null
  }
}

function youtubeVideoId(u: URL, host: string): string | null {
  if (host === 'youtu.be') return u.pathname.split('/')[1] || null
  const v = u.searchParams.get('v')
  if (v) return v
  const m = u.pathname.match(/^\/(shorts|live|embed)\/([\w-]+)/)
  return m ? m[2] : null
}

/**
 * Clé de comparaison pour repérer un doublon dans la file : identifiant YouTube quand c'est possible,
 * sinon l'URL sans « www. », sans fragment, sans paramètres de suivi et sans barre finale.
 */
export function canonicalKey(url: string, asPlaylist = false): string {
  const u = parse(url.trim())
  if (!u) return url.trim().toLowerCase()
  const host = u.hostname.toLowerCase().replace(/^www\./, '')
  if (YT_HOSTS.has(host)) {
    const list = u.searchParams.get('list')
    if (list && (asPlaylist || u.pathname === '/playlist')) return `list:yt:${list}`
    const id = youtubeVideoId(u, host)
    if (id) return `yt:${id}`
  }
  const params = [...u.searchParams.entries()]
    .filter(([k]) => !TRACKING.test(k))
    .sort(([a], [b]) => a.localeCompare(b))
  const query = params.length ? `?${new URLSearchParams(params).toString()}` : ''
  const key = `${host}${u.pathname.replace(/\/+$/, '')}${query}`
  return asPlaylist ? `list:${key}` : key
}
