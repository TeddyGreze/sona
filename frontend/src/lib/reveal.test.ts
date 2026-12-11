import { describe, expect, it } from 'vitest'
import { revealScroll } from './reveal'

// Barre de 200 px de large ; marge de 24 px autour de l'élément révélé.
const view = (scrollLeft: number) => ({ scrollLeft, clientWidth: 200, scrollWidth: 400 })

describe('revealScroll', () => {
  it('ne bouge pas si l’élément est déjà entièrement visible', () => {
    expect(revealScroll(view(0), { left: 40, width: 80 }, 24)).toBeNull()
  })
  it('défile vers la droite pour montrer un élément coupé à droite, marge comprise', () => {
    // fin de l'élément à 260 : 260 + 24 − 200 = 84
    expect(revealScroll(view(0), { left: 180, width: 80 }, 24)).toBe(84)
  })
  it('défile vers la gauche pour montrer un élément coupé à gauche', () => {
    expect(revealScroll(view(150), { left: 100, width: 80 }, 24)).toBe(76)
  })
  it('reste dans les bornes du défilement', () => {
    expect(revealScroll(view(120), { left: 10, width: 60 }, 24)).toBe(0)
    expect(revealScroll(view(0), { left: 330, width: 70 }, 24)).toBe(200)
  })
  it('ne fait rien quand tout tient dans la barre', () => {
    expect(revealScroll({ scrollLeft: 0, clientWidth: 400, scrollWidth: 400 }, { left: 300, width: 90 }, 24)).toBeNull()
  })
})
