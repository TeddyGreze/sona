import { describe, expect, it } from 'vitest'
import { safeHttpUrl } from './safeUrl'

describe('safeHttpUrl', () => {
  it.each(['https://www.youtube.com/watch?v=x', 'http://example.com/a'])('garde %s', (url) => {
    expect(safeHttpUrl(url)).toBe(url)
  })
  it.each(['javascript:alert(1)', 'JavaScript:alert(1)', ' javascript:x', 'data:text/html,x', 'file:///c:/x', '', undefined, null])(
    'refuse %s',
    (url) => {
      expect(safeHttpUrl(url)).toBeNull()
    },
  )
})
