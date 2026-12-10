/** Réglages serveur, diagnostic, mise à jour de yt-dlp et redémarrage. */

export type CookieSummary = { count: number; domains: string[]; expires: number | null; expired: boolean }
export type CookieMode = 'none' | 'firefox' | 'file'
export type CookieUsage = 'needed' | 'always'
export type MetadataSettings = {
  itunes: boolean
  deezer: boolean
  lrclib: boolean
  acoustid: { configured: boolean; hint: string }
}
export type ServerSettings = {
  cookies: { mode: CookieMode; usage: CookieUsage; file: CookieSummary | null }
  metadata: MetadataSettings
}

export type Check = { name: string; ok: boolean; version: string; hint: string; warning: boolean }
export type SystemInfo = {
  versions: Record<'app' | 'python' | 'ytdlp' | 'ytdlpEjs' | 'ffmpeg' | 'jsRuntime', string>
  checks: Check[]
  cache: { bytes: number; path: string }
  dataDir: string
  errors: { time: number; context: string; message: string }[]
}
export type UpdateStatus = {
  state: 'idle' | 'running' | 'done' | 'failed'
  message: string
  newVersion: string | null
  restartRequired: boolean
  running: string
  installed: string
  latest: string | null
  updateAvailable: boolean
  supported: boolean
  reason: string
}
export type Health = { ok: boolean; pid: number; startedAt: number; supervised: boolean }

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(path, { ...init, headers: { 'Content-Type': 'application/json', ...init?.headers } })
  } catch {
    throw new Error('Le serveur local ne répond pas.')
  }
  if (!res.ok) {
    let detail = 'Une erreur est survenue.'
    try {
      detail = (await res.json()).detail ?? detail
    } catch {
      /* corps non JSON */
    }
    throw new Error(detail)
  }
  return (res.status === 204 ? undefined : await res.json()) as T
}

export const getSettings = () => call<ServerSettings>('/api/settings')
export const putSettings = (cookies: Partial<{ mode: CookieMode; usage: CookieUsage }>) =>
  call<ServerSettings>('/api/settings', { method: 'PUT', body: JSON.stringify({ cookies }) })
export const putMetadata = (metadata: Partial<{ itunes: boolean; deezer: boolean; lrclib: boolean; acoustidKey: string }>) =>
  call<ServerSettings>('/api/settings', { method: 'PUT', body: JSON.stringify({ metadata }) })
export const importCookies = (content: string) =>
  call<CookieSummary>('/api/settings/cookies', { method: 'POST', body: JSON.stringify({ content }) })
export const deleteCookies = () => call<void>('/api/settings/cookies', { method: 'DELETE' })
export const testCookies = () => call<{ ok: boolean; message: string }>('/api/settings/cookies/test', { method: 'POST' })

export const getSystem = () => call<SystemInfo>('/api/system')
export const clearCache = () => call<{ freed: number; removed: number }>('/api/system/cache/clear', { method: 'POST' })
export const getUpdate = (refresh = false) => call<UpdateStatus>(`/api/system/ytdlp${refresh ? '?refresh=true' : ''}`)
export const startUpdate = () => call<UpdateStatus>('/api/system/ytdlp/update', { method: 'POST' })
export const getHealth = () => call<Health>('/api/health')
export const requestRestart = () => call<{ restarting: boolean }>('/api/system/restart', { method: 'POST' })

/** Demande le redémarrage puis attend qu'un nouveau processus serveur réponde. */
export async function restartAndWait(timeoutMs = 45000): Promise<Health> {
  const before = await getHealth()
  await requestRestart()
  const deadline = Date.now() + timeoutMs
  while (Date.now() < deadline) {
    await new Promise((r) => setTimeout(r, 400))
    try {
      const now = await getHealth()
      if (now.pid !== before.pid) return now
    } catch {
      /* serveur en cours de redémarrage */
    }
  }
  throw new Error('Le serveur n’est pas revenu. Relancez « uv run music ».')
}
