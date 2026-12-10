import { useEffect, useRef } from 'react'

/** Une fenêtre modale (réglages, correspondance) est ouverte : les raccourcis de la page se taisent. */
export const modalOpen = () => typeof document !== 'undefined' && !!document.querySelector('dialog[open]')

export function isTextEntry(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false
  if (target.isContentEditable) return true
  if (target instanceof HTMLTextAreaElement || target instanceof HTMLSelectElement) return true
  if (target instanceof HTMLInputElement) {
    return !['checkbox', 'radio', 'button'].includes(target.type)
  }
  return false
}

/** Raccourcis globaux, ignorés pendant la saisie de texte. Clés : `event.code` (ex. « Space », « KeyI »),
 * ou `key:<caractère>` pour un caractère indépendant de la disposition du clavier (ex. « key:+ »). */
export function useHotkeys(handlers: Record<string, (e: KeyboardEvent) => void>, enabled = true) {
  const ref = useRef(handlers)
  useEffect(() => {
    ref.current = handlers
  })
  useEffect(() => {
    if (!enabled) return
    const onKey = (e: KeyboardEvent) => {
      // Sans ce garde-fou, Échap ne fermait plus les réglages et Espace lançait la piste derrière.
      if (e.metaKey || e.ctrlKey || e.altKey || isTextEntry(e.target) || modalOpen()) return
      const fn = ref.current[e.code] ?? ref.current[`key:${e.key}`]
      if (!fn) return
      e.preventDefault()
      fn(e)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [enabled])
}
