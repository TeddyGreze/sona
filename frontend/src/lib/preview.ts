export type PreviewFormat = 'm4a' | 'ogg' | 'wav'

/** Copies que le serveur sait produire, avec le type annoncé à `canPlayType` (ordre de préférence). */
const FALLBACKS: [PreviewFormat, string][] = [
  ['m4a', 'audio/mp4; codecs="mp4a.40.2"'],
  ['ogg', 'audio/ogg; codecs="opus"'],
  ['wav', 'audio/wav'],
]

/**
 * Format de pré-écoute à demander : null si la WebView lit la source telle quelle (Chrome, WebView2), sinon la
 * copie qu'elle lit avec certitude (WebKitGTK sans GStreamer complet, cas limites de WKWebView), WAV en dernier recours.
 */
export function previewFormat(canPlay: (mime: string) => string, sourceMime: string): PreviewFormat | null {
  if (!sourceMime || canPlay(sourceMime) !== '') return null
  const sure = FALLBACKS.find(([, mime]) => canPlay(mime) === 'probably')
  const maybe = FALLBACKS.find(([, mime]) => canPlay(mime) === 'maybe')
  return (sure ?? maybe ?? FALLBACKS[FALLBACKS.length - 1])[0]
}

/** Interroge le lecteur audio réel de la page. */
export function browserCanPlay(mime: string): string {
  return typeof document === 'undefined' ? 'probably' : document.createElement('audio').canPlayType(mime)
}
