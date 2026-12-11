/** Zone qui défile horizontalement (mesures en px, comme sur l'élément DOM). */
export type ScrollView = { scrollLeft: number; clientWidth: number; scrollWidth: number }

/**
 * Position de défilement qui rend `item` (position relative au contenu) entièrement visible,
 * avec `margin` px autour, ou `null` s'il l'est déjà.
 */
export function revealScroll(view: ScrollView, item: { left: number; width: number }, margin: number): number | null {
  const max = Math.max(0, view.scrollWidth - view.clientWidth)
  if (max === 0) return null
  const start = item.left - margin
  const end = item.left + item.width + margin - view.clientWidth
  let next = view.scrollLeft
  if (view.scrollLeft > start) next = start
  else if (view.scrollLeft < end) next = end
  next = Math.min(max, Math.max(0, next))
  return next === view.scrollLeft ? null : next
}
