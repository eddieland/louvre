import { describe, expect, it } from 'vitest'

import { controlOf, controlWords, ELEMENTS, labelOf, nameOf, wordsOf } from './elements'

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

    it.each([
        ['<button aria-label="Send"><b>Yes,\n send it</b></button>', 'b', 'Yes, send it'],
        ['<button aria-label="Close"><svg><path/></svg></button>', 'path', 'Close'],
        ['<a href="#two">Two</a>', 'a', 'Two'],
        ['<label for="q">How many</label><input id="q" placeholder="0">', 'input', 'How many'],
        ['<input placeholder="Search">', 'input', 'Search'],
        ['<input type="submit" value="Order">', 'input', 'Order'],
        ['<label>Size <select><option>S</option></select></label>', 'select', 'Size'],
        ['<button></button>', 'button', null],
    ])('calls the control of %s by its words, or its label', (html, selector, name) => {
        const control = controlOf(element(html, selector))
        expect(control && nameOf(control)).toBe(name)
    })

    it('takes a press of a label as its field, quoted by the label and never by what the field holds', () => {
        const labelled = controlOf(element('<label><b>Weekly</b> <input type="checkbox"></label>', 'b'))
        expect(labelled?.localName).toBe('input')
        expect(labelled && controlWords(labelled)?.localName).toBe('label')
        const choice = element('<label>Size <select><option>S</option></select></label>', 'select')
        expect(controlWords(choice)).toBeNull()
        expect(controlWords(element('<textarea aria-label="Note">Words</textarea>', 'textarea'))).toBeNull()
        expect(controlWords(element('<div role="tab">Two</div>', 'div'))?.textContent).toBe('Two')
    })

    it('leaves alone a link to another page, what is edited, and what is no control', () => {
        expect(controlOf(element('<a href="https://example.com/">Out</a>', 'a'))).toBeNull()
        expect(controlOf(element('<div contenteditable>Words</div>', 'div'))).toBeNull()
        expect(controlOf(element('<p>Words</p>', 'p'))).toBeNull()
    })
})
