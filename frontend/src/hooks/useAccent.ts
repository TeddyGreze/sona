import { useEffect } from 'react'
import { accentCss, pickAccent } from '../lib/color'

/** Teinte l'interface avec la couleur dominante de la pochette (image servie par l'API locale). */
export function useAccent(src: string | null) {
  useEffect(() => {
    const root = document.documentElement
    const reset = () => {
      root.style.removeProperty('--accent-light')
      root.style.removeProperty('--accent-dark')
    }
    if (!src) {
      reset()
      return
    }
    let cancelled = false
    const img = new Image()
    img.onload = () => {
      if (cancelled) return
      const size = 48
      const canvas = document.createElement('canvas')
      canvas.width = canvas.height = size
      const ctx = canvas.getContext('2d', { willReadFrequently: true })
      if (!ctx) return
      ctx.drawImage(img, 0, 0, size, size)
      const hsl = pickAccent(ctx.getImageData(0, 0, size, size).data)
      if (!hsl) return reset()
      root.style.setProperty('--accent-light', accentCss(hsl, 'light'))
      root.style.setProperty('--accent-dark', accentCss(hsl, 'dark'))
    }
    img.src = src
    return () => {
      cancelled = true
    }
  }, [src])

  // En quittant l'éditeur, l'interface reprend son accent par défaut.
  useEffect(
    () => () => {
      document.documentElement.style.removeProperty('--accent-light')
      document.documentElement.style.removeProperty('--accent-dark')
    },
    [],
  )
}
