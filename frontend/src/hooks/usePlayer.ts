import { useCallback, useEffect, useRef, useState } from 'react'

export type PlayerBounds = { start: number; end: number; fadeIn: number; fadeOut: number; loop: boolean }

/** Gain des fondus à l'instant t, identique à `afade` (linéaire) côté export. */
export function fadeGain(t: number, { start, end, fadeIn, fadeOut }: PlayerBounds): number {
  if (t < start || t > end) return 1
  let g = 1
  if (fadeIn > 0 && t < start + fadeIn) g = (t - start) / fadeIn
  if (fadeOut > 0 && t > end - fadeOut) g = Math.min(g, (end - t) / fadeOut)
  return Math.min(1, Math.max(0, g))
}

/**
 * Lecteur de pré-écoute : un <audio> natif (lecture en streaming, recherche instantanée)
 * piloté à chaque image pour la boucle, l'arrêt programmé et l'aperçu des fondus.
 */
export function usePlayer(src: string | null, bounds: PlayerBounds) {
  const audioRef = useRef<HTMLAudioElement | null>(null)
  if (audioRef.current === null && typeof Audio !== 'undefined') audioRef.current = new Audio()
  const boundsRef = useRef(bounds)
  const stopAt = useRef<number | null>(null)
  const [playing, setPlaying] = useState(false)
  const [time, setTime] = useState(0)

  useEffect(() => {
    boundsRef.current = bounds
  }, [bounds])

  useEffect(() => {
    const audio = audioRef.current
    if (!audio || !src) return
    audio.preload = 'auto'
    audio.src = src
    const onPlay = () => setPlaying(true)
    const onPause = () => setPlaying(false)
    const onSeeked = () => setTime(audio.currentTime)
    audio.addEventListener('play', onPlay)
    audio.addEventListener('pause', onPause)
    audio.addEventListener('ended', onPause)
    audio.addEventListener('seeked', onSeeked)
    return () => {
      audio.pause()
      audio.removeEventListener('play', onPlay)
      audio.removeEventListener('pause', onPause)
      audio.removeEventListener('ended', onPause)
      audio.removeEventListener('seeked', onSeeked)
      audio.removeAttribute('src')
      audio.load()
    }
  }, [src])

  useEffect(() => {
    const audio = audioRef.current
    if (!audio || !playing) return
    let frame = 0
    const tick = () => {
      const b = boundsRef.current
      let t = audio.currentTime
      if (stopAt.current !== null && t >= stopAt.current) {
        const at = stopAt.current
        stopAt.current = null
        audio.pause()
        audio.currentTime = at
        t = at
      } else if (b.loop && stopAt.current === null && t >= b.end) {
        audio.currentTime = b.start
        t = b.start
      }
      audio.volume = fadeGain(t, b)
      setTime(t)
      frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(frame)
  }, [playing])

  const seek = useCallback((t: number) => {
    const audio = audioRef.current
    if (!audio) return
    audio.currentTime = Math.max(0, t)
    setTime(audio.currentTime)
  }, [])

  /** Joue [from, to] puis s'arrête ; sans `to`, joue jusqu'au bout (ou en boucle). */
  const playRange = useCallback((from: number, to?: number) => {
    const audio = audioRef.current
    if (!audio) return
    audio.currentTime = Math.max(0, from)
    stopAt.current = to ?? null
    void audio.play().catch(() => setPlaying(false))
  }, [])

  const toggle = useCallback(() => {
    const audio = audioRef.current
    if (!audio) return
    if (!audio.paused) {
      audio.pause()
      return
    }
    const { start, end, loop } = boundsRef.current
    const t = audio.currentTime
    const atEnd = audio.duration > 0 && t >= audio.duration - 0.05
    const from = atEnd || (loop && (t < start || t >= end)) ? start : t
    playRange(from)
  }, [playRange])

  const pause = useCallback(() => audioRef.current?.pause(), [])

  return { playing, time, seek, playRange, toggle, pause }
}
