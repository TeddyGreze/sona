import { describe, expect, it } from 'vitest'
import { previewFormat } from './preview'

const player = (support: Record<string, '' | 'maybe' | 'probably'>) => (mime: string) => support[mime] ?? ''
const WEBM = 'audio/webm; codecs="opus"'

describe('previewFormat', () => {
  it('garde la source quand la WebView sait la lire', () => {
    expect(previewFormat(player({ [WEBM]: 'probably' }), WEBM)).toBeNull()
    expect(previewFormat(player({ [WEBM]: 'maybe' }), WEBM)).toBeNull()
  })
  it('prend une copie que la WebView lit avec certitude, de préférence', () => {
    const webkitgtk = player({ 'audio/mp4; codecs="mp4a.40.2"': 'maybe', 'audio/ogg; codecs="opus"': 'probably' })
    expect(previewFormat(webkitgtk, WEBM)).toBe('ogg')
  })
  it('choisit le M4A pour Safari et WKWebView', () => {
    expect(previewFormat(player({ 'audio/mp4; codecs="mp4a.40.2"': 'probably', 'audio/wav': 'probably' }), WEBM)).toBe('m4a')
  })
  it('se rabat sur le WAV quand rien n’est annoncé', () => {
    expect(previewFormat(player({}), WEBM)).toBe('wav')
  })
  it('sans type connu pour la source, ne change rien', () => {
    expect(previewFormat(player({}), '')).toBeNull()
  })
})
