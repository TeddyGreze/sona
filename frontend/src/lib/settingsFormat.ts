import type { CookieSummary, SystemInfo } from '../settingsApi'

export function relativeTime(seconds: number, now = Date.now() / 1000): string {
  const d = Math.max(0, now - seconds)
  if (d < 60) return 'à l’instant'
  if (d < 3600) return `il y a ${Math.round(d / 60)} min`
  if (d < 86400) return `il y a ${Math.round(d / 3600)} h`
  return `il y a ${Math.round(d / 86400)} j`
}

export function cookieLine(s: CookieSummary): string {
  const shown = s.domains.slice(0, 2).join(', ')
  const rest = s.domains.length - 2
  const sites = rest > 0 ? `${shown} et ${rest} ${rest > 1 ? 'autres sites' : 'autre site'}` : shown
  return `${s.count} ${s.count > 1 ? 'cookies' : 'cookie'} pour ${sites}`
}

export const dateLabel = (seconds: number) =>
  new Date(seconds * 1000).toLocaleDateString('fr-FR', { day: 'numeric', month: 'long', year: 'numeric' })

/** Rapport à copier pour un signalement : versions, vérifications, erreurs. Aucun chemin personnel ni cookie. */
export function buildReport(info: SystemInfo, now = Date.now() / 1000): string {
  const v = info.versions
  const lines = [
    `Musique ${v.app} · Python ${v.python}`,
    `yt-dlp ${v.ytdlp} (ejs ${v.ytdlpEjs}) · ffmpeg ${v.ffmpeg} · ${v.jsRuntime || 'aucun runtime JS'}`,
    '',
    ...info.checks.map((c) => `${c.ok ? (c.warning ? '!' : '✓') : '✗'} ${c.name} ${c.version}${c.hint && !c.ok ? ` — ${c.hint}` : ''}`),
    '',
    info.errors.length ? 'Dernières erreurs :' : 'Aucune erreur récente.',
    ...info.errors.map((e) => `- ${relativeTime(e.time, now)} · ${e.context} · ${e.message}`),
  ]
  return lines.join('\n')
}
