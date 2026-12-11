import { useEffect } from 'react'
import { clientReport } from '../lib/clientReport'
import { externalHref, isDesktop, openExternal } from '../lib/desktop'
import { browserCanPlay } from '../lib/preview'

/**
 * Comportements propres à la fenêtre de bureau, plus la remontée des violations de CSP (comptées par le
 * diagnostic et par les tests de fumée sur chaque WebView, navigateur compris).
 */
export function useDesktopShell() {
  useEffect(() => {
    const onViolation = (e: SecurityPolicyViolationEvent) => {
      void fetch('/api/diagnostics/csp', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ directive: e.violatedDirective.slice(0, 100), blocked: (e.blockedURI || '').slice(0, 300) }),
      }).catch(() => undefined)
    }
    document.addEventListener('securitypolicyviolation', onViolation)
    // Constat de la WebView (moteur, formats lus, repli de pré-écoute) pour le diagnostic et les tests de fumée.
    void fetch('/api/diagnostics/client', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(clientReport(browserCanPlay, navigator.userAgent, isDesktop())),
    }).catch(() => undefined)
    if (!isDesktop()) return () => document.removeEventListener('securitypolicyviolation', onViolation)

    // Un lien vers un autre site s'ouvre dans le navigateur du système, jamais dans la fenêtre de l'application.
    const onClick = (e: MouseEvent) => {
      const link = (e.target as Element | null)?.closest?.('a[href]') as HTMLAnchorElement | null
      const href = link && externalHref(link.href, window.location.origin)
      if (!href) return
      e.preventDefault()
      void openExternal(href)
    }
    document.addEventListener('click', onClick, true)
    return () => {
      document.removeEventListener('securitypolicyviolation', onViolation)
      document.removeEventListener('click', onClick, true)
    }
  }, [])
}
