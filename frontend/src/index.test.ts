import { describe, expect, it } from 'vitest'
import indexHtml from '../index.html?raw'

describe('frontend document metadata', () => {
  it('uses the Counterplay product title in the browser tab', () => {
    expect(indexHtml).toContain(
      '<title>Counterplay — VALORANT Tactical Intelligence</title>',
    )
  })
})