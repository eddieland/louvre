import { describe, expect, it } from 'vitest'

import { ELEMENTS, labelOf, wordsOf } from './elements'

function element(html: string, selector: string): Element {
    const doc = new DOMParser().parseFromString(html, 'text/html')
    const found = doc.querySelector(selector)
    if (!found) {
        throw new Error(`no ${selector}`)
    }
    return found
}

describe('elements', () => {
    it('quotes a cell by its own words', () => {
        const cell = element('<table><tr><th>p95</th><td>212 ms</td></tr></table>', 'td')
        expect(cell.matches(ELEMENTS)).toBe(true)
        expect(wordsOf(cell)?.textContent).toBe('212 ms')
    })

    it("quotes an image or a chart in a figure by the figure's caption", () => {
        const html = '<figure><img alt="p95 by day"><figcaption>p95 rose on Friday</figcaption></figure>'
        expect(wordsOf(element(html, 'img'))?.textContent).toBe('p95 rose on Friday')
    })

    it('quotes an SVG by its own text, and one with none by its title', () => {
        const drawn = element('<svg><text>Friday 212 ms</text></svg>', 'svg')
        expect(wordsOf(drawn)).toBe(drawn)
        const bare = element('<svg><title>Latency by day</title><rect/></svg>', 'svg')
        expect(wordsOf(bare)).toBe(bare)
        expect(labelOf(bare)).toBe('Latency by day')
    })

    it('names an image with no words on the page by its alt, or by nothing', () => {
        expect(wordsOf(element('<img alt="The  new  drawer">', 'img'))).toBeNull()
        expect(labelOf(element('<img alt="The  new  drawer">', 'img'))).toBe('The new drawer')
        expect(labelOf(element('<canvas></canvas>', 'canvas'))).toBeNull()
    })
})
