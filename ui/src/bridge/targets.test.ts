import { describe, expect, it } from 'vitest'

import { namesOf, pick, siblings, textHost } from './targets'
import { readText } from './text'

function page(html: string): void {
    document.body.innerHTML = html
}

function one(selector: string): Element {
    const found = document.querySelector(selector)
    if (!found) {
        throw new Error(`no ${selector}`)
    }
    return found
}

const text = () => readText(document.documentElement)

describe('pick', () => {
    it('is the element pointed at, a drawing whole, and never the page or what Louvre put on it', () => {
        page('<main><p>A <em>word</em><br></p><svg><g><rect/></g></svg></main><div data-louvre><i>1</i></div>')
        expect(pick(one('em'))).toBe(one('em'))
        expect(pick(one('br'))).toBe(one('p'))
        expect(pick(one('rect'))).toBe(one('svg'))
        expect(pick(document.body)).toBeNull()
        expect(pick(one('i'))).toBeNull()
    })
})

describe('textHost', () => {
    it('is the whole passage a word is in, and none for one with blocks', () => {
        page('<section><p>The <em>slow <code>cache</code></em><br>misses</p></section>')
        expect(textHost(one('code'))).toBe(one('p'))
        expect(textHost(one('p'))).toBe(one('p'))
        expect(textHost(one('section'))).toBeNull()
    })

    it('is the one element with words inside one that has none of its own', () => {
        page('<table><tr><td><a href="#a">212 ms</a></td></tr></table><nav><a>One</a> <a>Two</a></nav>')
        expect(textHost(one('td'))).toBe(one('td a'))
        expect(textHost(one('nav'))).toBeNull()
        expect(textHost(one('nav a'))).toBe(one('nav a'))
    })

    it('is none for a drawing, a control, an image, or lines as they were written', () => {
        page('<svg><text>Friday</text></svg><textarea>words</textarea><img alt="A chart"><pre>if x:\n  <b>y</b></pre>')
        expect(textHost(one('pre'))).toBeNull()
        expect(textHost(one('pre b'))).toBeNull()
        expect(textHost(one('svg'))).toBeNull()
        expect(textHost(one('textarea'))).toBeNull()
        expect(textHost(one('img'))).toBeNull()
    })
})

describe('siblings', () => {
    it('are those an element may be moved among: none in a line of text, or for a cell of a row', () => {
        page('<ul><li>1</li><script></script><li>2</li></ul><p>A <em>b</em> <i>c</i></p><table><tr><td>1<td>2</table>')
        expect(siblings(one('li')).map((element) => element.textContent)).toEqual(['1', '2'])
        expect(siblings(one('em'))).toEqual([])
        expect(siblings(one('td'))).toEqual([])
    })
})

/** The page's names, as it is now. */
const taken = () => {
    const names = namesOf(document)
    names.take([...document.querySelectorAll('*')])
    return names
}

describe('names', () => {
    it('names an element by its opening words, and which of its tag it was as published', () => {
        page('<h1 id="top" class="title">Cache report</h1><p>The cache is slow.</p><p>Shard it.</p><img alt="A chart">')
        const names = taken()
        const [first, second] = document.querySelectorAll('p')
        second?.after(first ?? '')
        expect(names.name(one('h1'), text())).toMatchObject({ tag: 'h1', index: 0, id: 'top', classes: ['title'] })
        expect(names.name(one('p'), text())).toMatchObject({ index: 1, quote: { exact: 'Shard it.' }, label: null })
        expect(names.name(one('img'), text())).toMatchObject({ quote: null, label: 'A chart' })
    })

    it('finds each element it named on the same page loaded again, like ones and wordless ones too', () => {
        const html = '<div><div><p>Same</p></div><p>Same</p><p>0</p><p>0</p><hr><hr class="b"><canvas></canvas></div>'
        page(html)
        const names = taken()
        const named = [...document.body.querySelectorAll('*')].map((element) => names.name(element, text()))
        page(html)
        const again = taken()
        const found = named.map((target) => again.find(target, text(), false))
        expect(found).toEqual([...document.body.querySelectorAll('*')])
    })

    it('finds one on a later version by its words wherever they are, and none when two could be it', () => {
        page('<h2>Plan</h2><p>Shard it.</p><p>0</p><canvas></canvas><img alt="A chart">')
        const names = taken()
        const [shard, zero] = [...document.querySelectorAll('p')].map((p) => names.name(p, text()))
        const [canvas, img] = ['canvas', 'img'].map((tag) => names.name(one(tag), text()))
        page('<p>New.</p><h2>Plan</h2><p>0</p><p>0</p><canvas></canvas><p>Shard it.</p><img alt="A chart">')
        const later = taken()
        const find = (target: typeof shard) => target && later.find(target, text(), true)
        expect(find(shard)).toBe(document.querySelectorAll('p')[3])
        expect(find(zero)).toBeNull()
        expect(find(canvas)).toBeNull()
        expect(find(img)).toBe(one('img'))
    })
})
