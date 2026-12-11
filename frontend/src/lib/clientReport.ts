import { previewFormat } from './preview'

/** Format le plus courant des sources (YouTube) : sert à vérifier le repli de pré-écoute de la WebView. */
const TYPICAL_SOURCE = 'audio/webm; codecs="opus"'
const PROBES = {
  webm: TYPICAL_SOURCE,
  m4a: 'audio/mp4; codecs="mp4a.40.2"',
  ogg: 'audio/ogg; codecs="opus"',
  wav: 'audio/wav',
} as const

/** Constat de la page sur sa WebView : moteur, pont de bureau, formats lus, format de pré-écoute retenu. */
export function clientReport(canPlay: (mime: string) => string, userAgent: string, desktop: boolean) {
  const answers = Object.fromEntries(Object.entries(PROBES).map(([k, mime]) => [k, canPlay(mime)])) as Record<keyof typeof PROBES, string>
  return {
    userAgent: userAgent.slice(0, 500),
    desktop,
    sourceMime: TYPICAL_SOURCE,
    previewChoice: previewFormat(canPlay, TYPICAL_SOURCE),
    canPlay: answers,
  }
}
