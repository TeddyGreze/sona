import { describe, expect, it } from 'vitest'
import { clientReport } from './clientReport'

describe('clientReport', () => {
  it('décrit ce que la WebView sait lire et le format de pré-écoute qui en découle', () => {
    const webkitgtk = (mime: string) => (mime.includes('ogg') ? 'probably' : '')
    expect(clientReport(webkitgtk, 'Mozilla/5.0 AppleWebKit', true)).toEqual({
      userAgent: 'Mozilla/5.0 AppleWebKit',
      desktop: true,
      sourceMime: 'audio/webm; codecs="opus"',
      previewChoice: 'ogg',
      canPlay: { webm: '', m4a: '', ogg: 'probably', wav: '' },
    })
  })
  it('garde la source quand la WebView la lit', () => {
    expect(clientReport(() => 'probably', 'Chrome', false).previewChoice).toBeNull()
  })
})
