import { describe, expect, it } from 'vitest'
import { buildReport, cookieLine, relativeTime } from './settingsFormat'

describe('relativeTime', () => {
  const now = 1_000_000
  it.each([
    [now - 20, 'à l’instant'],
    [now - 180, 'il y a 3 min'],
    [now - 7200, 'il y a 2 h'],
    [now - 86400 * 4, 'il y a 4 j'],
  ])('%d → %s', (t, label) => {
    expect(relativeTime(t, now)).toBe(label)
  })
})

describe('cookieLine', () => {
  it('résume sans rien révéler', () => {
    expect(cookieLine({ count: 128, domains: ['youtube.com', 'instagram.com', 'a.com', 'b.com', 'c.com'], expires: null, expired: false })).toBe(
      '128 cookies pour youtube.com, instagram.com et 3 autres sites',
    )
    expect(cookieLine({ count: 1, domains: ['youtube.com'], expires: null, expired: false })).toBe('1 cookie pour youtube.com')
  })
})

describe('buildReport', () => {
  it('liste versions, vérifications et erreurs', () => {
    const text = buildReport(
      {
        versions: { app: '0.1.0', python: '3.14.2', ytdlp: '2026.12.06', ytdlpEjs: '0.9.0', ffmpeg: '8.0.1', jsRuntime: 'node v24' },
        checks: [{ name: 'ffmpeg', ok: true, version: '8.0.1', hint: '', warning: false }],
        cache: { bytes: 2_500_000, path: 'C:\\tmp' },
        dataDir: 'C:\\Users\\x\\AppData\\Local\\Musique',
        errors: [{ time: 1_000_000, context: 'https://youtu.be/x', message: 'Vidéo privée.' }],
      },
      1_000_060,
    )
    expect(text).toContain('yt-dlp 2026.12.06')
    expect(text).toContain('✓ ffmpeg 8.0.1')
    expect(text).toContain('Vidéo privée.')
    expect(text).not.toContain('AppData')
  })
})
