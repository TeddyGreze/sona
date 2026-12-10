import { describe, expect, it } from 'vitest'
import { canonicalKey, extractUrls } from './urls'

describe('extractUrls', () => {
  it('sépare lignes, espaces, virgules et points-virgules', () => {
    const text = 'https://youtu.be/a\nhttps://soundcloud.com/x/y  youtu.be/b, https://www.tiktok.com/@u/video/1;vimeo.com/2'
    expect(extractUrls(text)).toEqual([
      'https://youtu.be/a',
      'https://soundcloud.com/x/y',
      'youtu.be/b',
      'https://www.tiktok.com/@u/video/1',
      'vimeo.com/2',
    ])
  })
  it('ignore le texte qui n’est pas un lien et la ponctuation finale', () => {
    expect(extractUrls('Écoute ça : https://youtu.be/abc). Et voilà')).toEqual(['https://youtu.be/abc'])
  })
  it('renvoie une liste vide sans lien', () => {
    expect(extractUrls('bonjour à tous')).toEqual([])
  })
})

describe('canonicalKey', () => {
  it.each([
    'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
    'youtube.com/watch?v=dQw4w9WgXcQ&t=42s',
    'https://youtu.be/dQw4w9WgXcQ?si=abc',
    'https://music.youtube.com/watch?v=dQw4w9WgXcQ&feature=share',
    'https://m.youtube.com/watch?v=dQw4w9WgXcQ',
    'https://www.youtube.com/shorts/dQw4w9WgXcQ',
    'https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=RDdQw4w9WgXcQ',
  ])('même vidéo YouTube : %s', (url) => {
    expect(canonicalKey(url)).toBe('yt:dQw4w9WgXcQ')
  })
  it('les playlists sont distinctes des vidéos', () => {
    expect(canonicalKey('https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PL1', true)).toBe('list:yt:PL1')
    expect(canonicalKey('https://www.youtube.com/playlist?list=PL1')).toBe('list:yt:PL1')
  })
  it('normalise les autres sites sans paramètres de suivi', () => {
    expect(canonicalKey('https://SoundCloud.com/a/b/?utm_source=x&si=1#t=3')).toBe(
      canonicalKey('soundcloud.com/a/b'),
    )
    expect(canonicalKey('https://soundcloud.com/a/b')).not.toBe(canonicalKey('https://soundcloud.com/a/c'))
  })
})
