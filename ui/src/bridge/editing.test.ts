import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { opOf } from './edits'
import type { Action, Op } from './edits'
import { editingOf } from './editing'
import type { Editing } from './editing'
import { CHANNEL, fromBridge } from './protocol'
import type { FromBridge } from './protocol'

const PAGE =
    '<main><h1>Cache report</h1>' +
    '<p style="color: red">The cache is <em>slow under load</em>, because every miss takes the lock.</p>' +
    '<p id="shard">We should shard it.</p><ul><li>One</li> <li>Two</li> <li>Three</li></ul>' +
    '<a href="https://example.test/">Read more</a><button>Go</button></main>'
const colors = { accent: 'red', ink: 'black', paper: 'white' }

let editing: Editing | undefined
let sent: FromBridge[] = []

/** Open a page of its own, in edit mode. */
function load(html: string): void {
    editing?.hear({ channel: CHANNEL, type: 'edit', on: false, colors })
    document.body.innerHTML = html
    sent = []
    editing = editingOf({
        doc: document,
        // Every message is one the page would take.
        send: (message) => {
            sent.push(fromBridge(message) ?? message)
        },
        moved: () => {},
        trusted: () => true,
    })
    editing.hear({ channel: CHANNEL, type: 'edit', on: true, colors })
}

function one(selector: string): HTMLElement {
    const found = document.querySelector<HTMLElement>(selector)
    if (!found) {
        throw new Error(`no ${selector}`)
    }
    return found
}

const act = (action: Action) => editing?.hear({ channel: CHANNEL, type: 'edit-do', action })
const set = (id: string, op: Op | null) => editing?.hear({ channel: CHANNEL, type: 'edit-set', id, op })
const click = (selector: string) =>
    one(selector).dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }))
const press = (key: string, more: KeyboardEventInit = {}) => {
    const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...more })
    ;(document.activeElement ?? document.body).dispatchEvent(event)
    return event
}
/** Type, as the browser would: the words of a text node made `words`, and the event that says so. */
const typeWords = (node: Node | null, words: string) => {
    if (node instanceof Text) {
        node.data = words
        node.parentElement?.dispatchEvent(new InputEvent('input', { bubbles: true }))
    }
}
/** Type at the end of what is being edited. */
const typeOn = (words: string) => {
    const text = document.activeElement?.lastChild
    if (text instanceof Text) {
        typeWords(text, text.data + words)
        document.getSelection()?.collapse(text, text.length)
        document.dispatchEvent(new Event('selectionchange'))
    }
}
const ops = () => sent.flatMap((message) => (message.type === 'edit-op' ? [message] : []))
const last = () => {
    const [said] = ops().slice(-1)
    if (!said) {
        throw new Error('no op')
    }
    return said
}
const selected = () => {
    editing?.draw()
    const [said] = sent.flatMap((message) => (message.type === 'edit-selected' ? [message.picked] : [])).slice(-1)
    return said ?? null
}

const missed = () => sent.flatMap((message) => (message.type === 'edit-missed' ? [message.id] : []))
/** Draw an element again as the page's scripts would, with the markup it was published with. */
const redraw = (selector: string, html: string) => {
    one(selector).outerHTML = html
    editing?.touched()
    editing?.settle()
    return one(selector)
}

const list = () => one('ul').textContent
/** The words now where a passage of the page as published was. */
const place = (exact: string) => editing?.place({ exact, prefix: '', suffix: '' })?.toString()
/** Make one of each kind of change, and return the page they made and the ops they are. */
const makeAll = () => {
    click('li')
    press('ArrowDown', { altKey: true })
    click('#shard')
    act({ kind: 'style', set: { color: 'blue' } })
    press('ArrowUp', { altKey: true })
    press('Enter')
    typeWords(one('#shard').firstChild, 'Shard it.')
    press('Enter')
    click('p:not([id])')
    press('Enter')
    typeWords(one('p:not([id])').firstChild, 'Our cache is ')
    press('Enter')
    click('h1')
    press('Delete')
    const now = new Map(ops().map(({ id, op }) => [id, op]))
    return { html: document.body.innerHTML, now }
}

beforeEach(() => {
    vi.useFakeTimers()
    load(PAGE)
})

afterEach(() => {
    editing?.hear({ channel: CHANNEL, type: 'edit', on: false, colors })
    vi.useRealTimers()
})

describe('the page while it is edited', () => {
    it('is a stop for Tab, so a keyboard comes back into it, and is left as it was', () => {
        const off = () => editing?.hear({ channel: CHANNEL, type: 'edit', on: false, colors })
        expect(document.body.tabIndex).toBe(0)
        off()
        expect(document.body.hasAttribute('tabindex')).toBe(false)

        document.body.setAttribute('tabindex', '-1')
        editing?.hear({ channel: CHANNEL, type: 'edit', on: true, colors })
        expect(document.body.tabIndex).toBe(0)
        off()
        expect(document.body.getAttribute('tabindex')).toBe('-1')
        document.body.removeAttribute('tabindex')
    })
})

describe('selecting', () => {
    it('holds on a page that draws all of itself again before the next frame', () => {
        click('#shard')
        const again = () => {
            one('main').outerHTML = PAGE
            editing?.touched()
        }
        again()
        expect(selected()?.target).toMatchObject({ tag: 'p', id: 'shard' })
        again()
        act({ kind: 'style', set: { color: 'blue' } })
        expect(one('#shard').style.color).toBe('blue')
        again()
        press('Delete')
        expect(last().op).toMatchObject({ op: 'hide', target: { tag: 'p', id: 'shard' } })
    })

    it('edits by a double click what its first press selected, though the page scrolled in between', () => {
        click('#shard')
        // What had come under the pointer by the second.
        one('h1').dispatchEvent(new MouseEvent('dblclick', { bubbles: true }))
        expect(document.activeElement).toBe(one('#shard'))
        press('Escape')
        const under = vi.fn<Document['elementFromPoint']>(() => one('h1'))
        Object.assign(document, { elementFromPoint: under })
        one('h1').dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 2 }))
        Reflect.deleteProperty(document, 'elementFromPoint')
        expect(document.activeElement).toBe(one('#shard'))
    })

    it('takes what is under the pointer when the page drew it again as it was pressed', () => {
        // The browser then says the click was on what holds both.
        const under = vi.fn<Document['elementFromPoint']>(() => one('#shard'))
        Object.assign(document, { elementFromPoint: under })
        const event = new MouseEvent('click', { bubbles: true, detail: 1, clientX: 30, clientY: 40 })
        one('main').dispatchEvent(event)
        Reflect.deleteProperty(document, 'elementFromPoint')
        expect(under).toHaveBeenCalledWith(30, 40)
        expect(selected()?.target.id).toBe('shard')
    })

    it('tells the page what a click selected, by its words, and what may be done to it', () => {
        expect(click('#shard')).toBe(false)
        expect(selected()).toMatchObject({
            target: { tag: 'p', index: 1, id: 'shard', quote: { exact: 'We should shard it.' } },
            words: 'We should shard it.',
            can: { text: true, up: true, down: true },
        })
    })

    it('keeps the page from hearing the click, or following its link, until edit mode is off', () => {
        const heard = vi.fn<(event: Event) => void>((event) => event.preventDefault())
        document.body.addEventListener('click', heard)
        click('a')
        expect(heard).not.toHaveBeenCalled()
        editing?.hear({ channel: CHANNEL, type: 'edit', on: false, colors })
        click('a')
        expect(heard).toHaveBeenCalledOnce()
        document.body.removeEventListener('click', heard)
        expect(document.querySelectorAll('[data-louvre]')).toHaveLength(0)
        expect(document.documentElement.outerHTML).not.toContain('louvre')
    })

    it('steps by the arrow keys, in and out, and leaves by Escape', () => {
        press('ArrowDown')
        expect(selected()?.target.tag).toBe('main')
        press('ArrowRight')
        expect(selected()?.target.tag).toBe('h1')
        press('ArrowDown')
        press('ArrowDown')
        expect(selected()?.target.tag).toBe('em')
        press('ArrowUp')
        expect(selected()?.target).toMatchObject({ tag: 'p', index: 0 })
        press('ArrowLeft')
        expect(selected()?.target.tag).toBe('main')
        press('Escape')
        expect(selected()).toBeNull()
        press('Escape')
        expect(sent.at(-1)).toMatchObject({ type: 'edit-key', key: 'escape' })
        expect(press('Tab').defaultPrevented).toBe(false)
    })
})

describe('words', () => {
    it('are edited in place, told as they change, and drawn from the op once done', () => {
        click('#shard')
        act({ kind: 'text' })
        const shard = one('#shard')
        expect(shard.getAttribute('contenteditable')).toBe('plaintext-only')
        typeWords(shard.firstChild, 'We must sha')
        // At once, so a version that lands in this moment finds the reader with a change to keep.
        expect(ops()).toHaveLength(1)
        typeWords(shard.firstChild, 'We must shard')
        typeWords(shard.firstChild, 'We must shard it.\u{A0}')
        expect(ops()).toHaveLength(1)
        vi.advanceTimersByTime(100)
        expect(ops()).toHaveLength(2)
        expect(last().op).toMatchObject({
            op: 'text',
            target: { id: 'shard' },
            quote: {
                exact: 'should',
                prefix: 'e every miss takes the lock. We',
                suffix: 'shard it. One Two Three Read mo',
            },
            after: 'must',
        })
        press('Enter')
        expect(shard.outerHTML).toBe('<p id="shard">We must shard it.</p>')
        expect(ops()).toHaveLength(2)
        expect(selected()?.target.quote?.exact).toBe('We should shard it.')
    })

    it('go back to what they were by Escape, and to nothing when typed back', () => {
        click('#shard')
        press('Enter')
        const words = one('#shard').firstChild
        typeWords(words, 'We may shard it.')
        vi.advanceTimersByTime(100)
        press('Escape')
        expect(last().op).toBeNull()
        expect(document.body.innerHTML).toBe(PAGE)
        expect(one('#shard').firstChild).toBe(words)

        press('Enter')
        typeWords(words, 'We may shard it.')
        press('Enter')
        const { id, op } = last()
        press('Enter')
        typeWords(words, 'We could shard it.')
        press('Escape')
        expect(last()).toEqual({ channel: CHANNEL, type: 'edit-op', id, op })
        expect(one('#shard').textContent).toBe('We may shard it.')
    })

    it('keep the markup inside them where it was not touched', () => {
        click('em')
        press('Enter')
        expect(selected()?.target.tag).toBe('p')
        const p = one('p')
        typeWords(p.lastChild, ' today, because every miss takes the lock.')
        press('Enter')
        expect(p.innerHTML).toBe('The cache is <em>slow under load</em> today, because every miss takes the lock.')
        expect(last().op).toMatchObject({ quote: { exact: 'load,' }, after: 'load today,' })
        set(last().id, null)
        expect(document.body.innerHTML).toBe(PAGE)
    })

    it('undo in steps while they are edited, then hand the key on', () => {
        click('#shard')
        press('Enter')
        const words = one('#shard').firstChild
        const before = new InputEvent('beforeinput', { bubbles: true, cancelable: true, inputType: 'insertText' })
        one('#shard').dispatchEvent(before)
        typeWords(words, 'We should shard it now.')
        press('z', { ctrlKey: true })
        expect(one('#shard').textContent).toBe('We should shard it.')
        press('Z', { ctrlKey: true, shiftKey: true })
        expect(one('#shard').textContent).toBe('We should shard it now.')
        press('z', { metaKey: true })
        expect(sent.some((message) => message.type === 'edit-key')).toBe(false)
        press('z', { metaKey: true })
        expect(sent.at(-1)).toMatchObject({ type: 'edit-key', key: 'undo' })
        expect(document.body.innerHTML).toBe(PAGE)
    })

    it("are what Louvre's page says at once, though they are being edited", () => {
        click('#shard')
        press('Enter')
        typeWords(one('#shard').firstChild, 'We may shard it.')
        vi.advanceTimersByTime(100)
        const { id } = last()
        typeWords(one('#shard').firstChild, 'We may shard it soon.')
        const told = ops().length
        set(id, null)
        vi.advanceTimersByTime(100)
        expect(ops()).toHaveLength(told)
        expect(document.body.innerHTML).toBe(PAGE)
    })

    it('take only plain text on one line', () => {
        click('#shard')
        press('Enter')
        const shard = one('#shard')
        const typed = (inputType: string) => {
            const event = new InputEvent('beforeinput', { bubbles: true, cancelable: true, inputType })
            shard.dispatchEvent(event)
            return event.defaultPrevented
        }
        expect(typed('insertText')).toBe(false)
        expect(typed('insertLineBreak')).toBe(true)
        expect(typed('formatBold')).toBe(true)
        expect(shard.hasAttribute('contenteditable')).toBe(true)
        expect(press('Enter', { shiftKey: true }).defaultPrevented).toBe(true)
        expect(shard.hasAttribute('contenteditable')).toBe(true)
        expect(typed('insertParagraph')).toBe(true)
        expect(shard.hasAttribute('contenteditable')).toBe(false)
    })
})

const HIDES = '<p>We <b>really</b> should shard it <i>today</i></p>'
const hide = (selector: string) => {
    click(selector)
    press('Delete')
}
/** What of the first passage shows. */
const reads = () => {
    const copy = one('p').cloneNode(true) as Element
    for (const hidden of copy.querySelectorAll('[style*="display: none"]')) {
        hidden.remove()
    }
    return copy.textContent.replaceAll(/\s+/gu, ' ').trim()
}

describe('words that repeat for longer than a quote tells apart', () => {
    const again = 'ha '.repeat(40).trim()

    it('are changed where they were by undo and redo, and nowhere where that is not known', () => {
        load(`<p>${again}</p>`)
        const typed = `${'ha '.repeat(20)}X${'ha '.repeat(20).trim()}`
        click('p')
        press('Enter')
        typeWords(one('p').firstChild, typed)
        press('Enter')
        const { id, op } = last()
        set(id, null)
        expect(one('p').textContent).toBe(again)
        set(id, op)
        expect(one('p').textContent).toBe(typed)
        load(`<p>${again}</p>`)
        set(id, op)
        expect(one('p').textContent).toBe(again)
        expect(missed()).toEqual([id])
    })
})

describe('words beside what the reader hid', () => {
    it('show as typed, and are told without it', () => {
        load(HIDES)
        hide('b')
        hide('i')
        click('p')
        press('Enter')
        // The browser puts the words in beside the hidden element, or takes it off the page with those by it.
        typeWords(one('p').childNodes[2] ?? null, 'must shard it soon')
        one('b').remove()
        press('Enter')
        expect(reads()).toBe('We must shard it soon')
        expect(last().op).toMatchObject({ quote: { exact: 'should shard it' }, after: 'must shard it soon' })
        expect([one('b').textContent, one('i').textContent]).toEqual(['really', 'today'])
        for (const { id } of ops().toReversed()) {
            set(id, null)
        }
        expect(document.body.innerHTML).toBe(HIDES)
    })

    it('show at its either end, whichever change came first', () => {
        const target = { index: 0, id: '', classes: [], label: null }
        const words = 'Really we should shard it today'
        const op = (exact: string, after: string): Op => ({
            op: 'text',
            target: { ...target, tag: 'p', quote: { exact: words, prefix: '', suffix: '' } },
            quote: { exact, prefix: '', suffix: '' },
            after,
        })
        const hides = ['b', 'i'].map((tag): [string, Op] => [
            tag,
            { op: 'hide', target: { ...target, tag, quote: null, label: null } },
        ])
        for (const [text, shows] of [
            [op('today', 'today now'), 'we should shard it now'],
            [op('Really', 'So Really'), 'So we should shard it'],
            [op('Really', 'Really So'), 'So we should shard it'],
            [op('Really we', 'They'), 'They should shard it'],
        ] as const) {
            for (const order of [
                [...hides, ['text', text] as const],
                [['text', text] as const, ...hides],
            ]) {
                load('<p><b>Really </b>we should shard it <i>today</i></p>')
                for (const [id, change] of order) {
                    // By the words the target has now, whichever was made first.
                    const quote = { exact: id === 'b' ? 'Really' : 'today', prefix: '', suffix: '' }
                    set(id, change.op === 'hide' ? { ...change, target: { ...change.target, quote } } : change)
                }
                expect(missed()).toEqual([])
                expect(reads()).toBe(shows)
            }
        }
    })
})

/** Draw a page's four images as its script would, each numbered. */
const drawImages = () => {
    one('main').innerHTML = [0, 1, 2, 3].map((n) => `<img data-n="${n}">`).join('')
}
const images = () => [...document.querySelectorAll('img')].map((img) => `${img.dataset['n']}${img.style.display}`)

describe('what the page draws again', () => {
    const shard = '<p id="shard">We should shard it.</p>'

    it('is still typed in, the caret where it was', () => {
        click('#shard')
        press('Enter')
        typeWords(one('#shard').firstChild, 'We should shard it now ')
        document.getSelection()?.collapse(one('#shard').firstChild, 'We should shard it now '.length)
        document.dispatchEvent(new Event('selectionchange'))
        const again = redraw('#shard', shard)
        expect(document.activeElement).toBe(again)
        expect(again.textContent).toBe('We should shard it now\u{A0}')
        expect(document.getSelection()?.focusOffset).toBe('We should shard it now '.length)
        vi.advanceTimersByTime(100)
        expect(last().op).toMatchObject({ after: 'it now' })
        // Drawn once more, before the page says so: a key is for its words all the same.
        one('#shard').outerHTML = shard
        press('Backspace')
        expect(ops().some(({ op }) => op?.op === 'hide')).toBe(false)
        expect(document.activeElement).toBe(one('#shard'))
        press('Enter')
        expect(one('#shard').outerHTML).toBe('<p id="shard">We should shard it now</p>')
        expect(last().op).toMatchObject({
            target: { index: 1, quote: { exact: 'We should shard it.' } },
            quote: { exact: 'it.', prefix: 'takes the lock. We should shard' },
            after: 'it now',
        })
        set(last().id, null)
        expect(document.body.innerHTML).toBe(PAGE)
    })

    it('is typed in where the caret was when the page moves it', () => {
        click('li')
        press('Enter')
        typeOn(' by t')
        const host = one('li')
        one('ul').append(host)
        document.getSelection()?.removeAllRanges()
        host.blur()
        press('e')
        expect(document.activeElement).toBe(host)
        expect(document.getSelection()?.focusNode).toBe(host.firstChild)
        expect(document.getSelection()?.focusOffset).toBe('One by t'.length)
    })

    it('takes no key as a command when what was typed in is gone, until the reader ends that', () => {
        click('#shard')
        press('Enter')
        typeWords(one('#shard').firstChild, 'We must shard it.')
        one('#shard').remove()
        editing?.settle()
        expect(missed()).toHaveLength(1)
        click('h1')
        one('h1').dispatchEvent(new Event('pointerdown', { bubbles: true }))
        press('Enter')
        one('h1').remove()
        editing?.settle()
        press('ArrowUp')
        press('Backspace')
        press('Backspace')
        expect(ops().some(({ op }) => op?.op === 'hide')).toBe(false)
        press('Escape')
        press('ArrowDown')
        press('Backspace')
        expect(last().op).toMatchObject({ op: 'hide' })
    })

    it('stays selected', () => {
        click('#shard')
        expect(selected()?.target.id).toBe('shard')
        redraw('#shard', shard)
        expect(selected()?.target).toMatchObject({ id: 'shard', index: 1 })
        press('Delete')
        expect(one('#shard').style.display).toBe('none')
    })

    it('is said to be gone once, however often it is drawn, and found when it is back', () => {
        click('#shard')
        press('Enter')
        typeWords(one('#shard').firstChild, 'We must shard it.')
        press('Enter')
        for (let i = 0; i < 100; i++) {
            redraw('#shard', shard)
            vi.advanceTimersByTime(50)
        }
        expect(missed()).toEqual([last().id])
        click('h1')
        act({ kind: 'style', set: { color: 'blue' } })
        const heading = one('h1')
        heading.remove()
        editing?.settle()
        document.querySelector('main')?.prepend(heading)
        editing?.settle()
        expect(missed()).toHaveLength(2)
        expect(sent.filter((message) => message.type === 'edit-found')).toMatchObject([{ id: last().id }])
    })

    it('is not said to be gone while the browser has it out of the words being typed', () => {
        click('em')
        act({ kind: 'style', set: { color: 'blue' } })
        press('Enter')
        const p = one('p')
        p.replaceChildren('The cache is slow under heavy load, because every miss takes the lock.')
        p.dispatchEvent(new InputEvent('input', { bubbles: true }))
        editing?.settle()
        press('Enter')
        editing?.settle()
        expect(missed()).toEqual([])
        expect(one('em').style.color).toBe('blue')
        expect(p.textContent).toContain('slow under heavy load')
    })

    it('is told apart from like ones by where it was, though the page made them after it was loaded', () => {
        load('<main></main>')
        drawImages()
        editing?.touched()
        click('img')
        press('ArrowDown', { altKey: true })
        press('ArrowDown', { altKey: true })
        click('[data-n="1"]')
        press('Delete')
        expect(last().op).toMatchObject({ target: { index: 1 } })
        const made = ['1none', '2', '0', '3']
        expect(images()).toEqual(made)
        drawImages()
        editing?.settle()
        expect(images()).toEqual(made)
    })
})

describe('what the page draws again while a change stands', () => {
    const shard = '<p id="shard">We should shard it.</p>'
    const lines = '<p id="a">First words here.</p><p id="b">We should shard it.</p><p id="c">Then we measure.</p>'
    const drawLines = () => {
        one('main').innerHTML = lines
        editing?.touched()
        editing?.settle()
    }

    it('is typed in and named as published, through more drawing, undo and redo, and a reload', () => {
        load(`<main>${lines}</main>`)
        click('#a')
        press('Enter')
        typeOn(' One')
        press('Enter')
        drawLines()
        click('#b')
        press('Enter')
        for (const word of [' Then', ' we', ' measure']) {
            typeOn(word)
            drawLines()
        }
        press('Enter')
        expect(one('#b').textContent).toBe('We should shard it. Then we measure')
        expect(last().op).toMatchObject({
            target: { index: 1, id: 'b', quote: { exact: 'We should shard it.', prefix: 'First words here.' } },
            quote: { exact: 'it.', prefix: 'rst words here. We should shard' },
            after: 'it. Then we measure',
        })
        const [made, now] = [document.body.innerHTML, new Map(ops().map(({ id, op }) => [id, op]))]
        for (const id of now.keys()) {
            set(id, null)
        }
        expect(document.body.innerHTML).toBe(`<main>${lines}</main>`)
        for (const [id, op] of now) {
            set(id, op)
        }
        expect(document.body.innerHTML).toBe(made)
        load(`<main>${lines}</main>`)
        for (const [id, op] of now) {
            set(id, op)
        }
        expect(document.body.innerHTML).toBe(made)
        expect(missed()).toEqual([])
    })

    it('is told apart from like ones by where it was, though one of them moved', () => {
        load('<main></main>')
        drawImages()
        editing?.touched()
        click('[data-n="0"]')
        press('ArrowDown', { altKey: true })
        press('ArrowDown', { altKey: true })
        drawImages()
        editing?.touched()
        editing?.settle()
        expect(images()).toEqual(['1', '2', '0', '3'])
        click('[data-n="1"]')
        press('Delete')
        expect(last().op).toMatchObject({ op: 'hide', target: { index: 1 } })
        const now = new Map(ops().map(({ id, op }) => [id, op]))
        for (const id of now.keys()) {
            set(id, null)
        }
        for (const [id, op] of now) {
            set(id, op)
        }
        expect(images()).toEqual(['1none', '2', '0', '3'])
    })

    it('is read around the words being typed, as published', () => {
        click('#shard')
        act({ kind: 'style', set: { color: 'blue' } })
        const id = last().id
        const op = last().op
        set(id, null)
        click('p:not([id])')
        press('Enter')
        typeWords(one('p:not([id])').lastChild, ', because of the lock we take.')
        redraw('#shard', shard)
        // Louvre's page puts one back on what was drawn since, and the words stay in the reader's hands.
        set(id, op)
        expect(one('#shard').style.color).toBe('blue')
        expect(document.activeElement).toBe(one('p:not([id])'))
        press('Enter')
        click('#shard')
        press('ArrowUp', { altKey: true })
        expect(last().op).toMatchObject({
            target: { index: 1, quote: { prefix: 'ause every miss takes the lock.' } },
            before: { index: 0, quote: { suffix: 'We should shard it. One Two Thr' } },
        })
    })

    it('is let go of once drawn anew, and left as published should the page put it back', () => {
        load('<main></main>')
        const items = ['One', 'Two', 'Three', 'Four'].map((word) => `<li>${word}</li>`).join('')
        const show = (drawn: Element) => {
            one('main').replaceChildren(drawn)
            editing?.touched()
            editing?.settle()
        }
        const fresh = () => {
            const drawn = document.createElement('ul')
            drawn.innerHTML = items
            return drawn
        }
        const first = fresh()
        show(first)
        click('li')
        press('ArrowDown', { altKey: true })
        click('li:last-child')
        act({ kind: 'style', set: { color: 'blue' } })
        const made = one('ul').innerHTML
        // What reading the page takes, as it is drawn again and again.
        const spied = vi.spyOn(Node.prototype, 'childNodes', 'get')
        const costs = Array.from({ length: 40 }, () => {
            const before = spied.mock.calls.length
            vi.advanceTimersByTime(1000)
            show(fresh())
            expect(one('ul').innerHTML).toBe(made)
            return spied.mock.calls.length - before
        })
        spied.mockRestore()
        expect(costs.at(-1)).toBe(costs[1])
        expect(first.innerHTML).toBe(items)
        vi.advanceTimersByTime(1000)
        show(first)
        expect(first.innerHTML).toBe(made)
        for (const id of new Set(ops().map((said) => said.id))) {
            set(id, null)
        }
        expect(first.innerHTML).toBe(items)
    })

    it('is looked for now and then while its element is gone, and found once the page draws it again', () => {
        const rows = [0, 1, 2, 3, 4, 5].map((i) => `<li>Row ${String(i)}</li>`).join('')
        load(`<main><ul>${rows}</ul><p>0</p></main>`)
        for (const i of [1, 2, 3, 4]) {
            click(`li:nth-child(${String(i)})`)
            act({ kind: 'style', set: { color: 'blue' } })
        }
        one('ul').innerHTML = '<li>Row 5</li>'
        editing?.touched()
        editing?.settle()
        vi.advanceTimersByTime(1100)
        const named = vi.spyOn(document, 'querySelectorAll')
        const looks = () => named.mock.calls.filter(([tag]) => tag === 'li').length
        // A second of a page that changes every frame.
        for (let i = 0; i < 60; i++) {
            one('p').textContent = String(i)
            vi.advanceTimersByTime(1000 / 60)
            editing?.touched()
            editing?.settle()
        }
        // For each of the four, whether every element like it is known; what they are named, once for all of them.
        expect(looks()).toBeGreaterThan(0)
        expect(looks()).toBeLessThanOrEqual(6 * 5)
        // Drawn again just after a look, on a page that then stays as it is.
        one('ul').innerHTML = rows
        editing?.touched()
        editing?.settle()
        vi.advanceTimersByTime(200)
        named.mockRestore()
        expect([...document.querySelectorAll('li')].map((each) => each.style.color)).toEqual([
            ...Array.from({ length: 4 }, () => 'blue'),
            '',
            '',
        ])
    })

    it('is made to the words the page wrote on an element it had taken away, not to those before', () => {
        load('<main><ul><li>Alpha is first</li><li id="beta">Beta costs 10 now</li></ul></main>')
        const beta = one('#beta')
        click('#beta')
        press('Enter')
        typeOn(' ok')
        press('Enter')
        beta.remove()
        beta.textContent = 'Beta costs 99 now'
        editing?.touched()
        editing?.settle()
        one('ul').append(beta)
        editing?.touched()
        editing?.settle()
        vi.advanceTimersByTime(1000)
        expect(beta.textContent).toBe('Beta costs 99 now ok')
    })

    it('is on the words once, and off them, when the page takes them away and puts the same ones back', () => {
        const words = ['Shard the lock now', 'Warm the cache first', 'Measure it again soon']
        load(`<main><ul>${words.map((said, i) => `<li id="r${i}">${said}</li>`).join('')}</ul></main>`)
        const rows = [...document.querySelectorAll('li')]
        const filter = (text: string) => {
            one('ul').replaceChildren(...rows.filter((row) => row.textContent.includes(text)))
            editing?.touched()
            editing?.settle()
        }
        click('#r1')
        press('Enter')
        typeOn(' then wait')
        press('Enter')
        const { id } = last()
        // As fast as a person types in the page's own filter.
        for (const text of ['S', 'Sh', 'Sha', 'Shar', 'Shard', 'Shard ', 'Shard t', 'Shard th']) {
            filter(text)
        }
        filter('')
        expect(one('#r1').textContent).toBe('Warm the cache first then wait')
        click('#r1')
        press('Enter')
        typeOn(' please')
        // Taken away as it is typed in, too.
        filter('Shard')
        filter('')
        expect(one('#r1').textContent).toBe('Warm the cache first then wait please')
        expect(last()).toMatchObject({ id, op: { quote: { exact: 'first' }, after: 'first then wait please' } })
        set(id, null)
        expect(rows.map((row) => row.textContent)).toEqual(words)
    })

    it('goes back in its place though the page drew only a like one beside it anew', () => {
        const items = ['One', 'Two', 'Three', 'Four'].map((word) => `<li id="${word}">${word}</li>`).join('')
        load(`<main><ul>${items}</ul></main>`)
        click('#One')
        press('ArrowDown', { altKey: true })
        const first = last().id
        click('#Four')
        press('ArrowUp', { altKey: true })
        expect(list()).toBe('TwoOneFourThree')
        redraw('#Four', '<li id="Four">Four</li>')
        expect(list()).toBe('TwoOneFourThree')
        set(first, null)
        expect(list()).toBe('OneTwoFourThree')
    })

    it('is not read again for each time the page draws what the reader left alone', () => {
        click('#shard')
        press('Delete')
        click('h1')
        editing?.draw()
        const read = vi.spyOn(document, 'childNodes', 'get')
        for (let i = 0; i < 20; i++) {
            one('ul').innerHTML = `<li>${i}</li>`
            editing?.touched()
            editing?.settle()
            editing?.draw()
        }
        expect(read).not.toHaveBeenCalled()
    })
})

describe('style, hiding, and order', () => {
    it('are made at once, and taken back to the page exactly as it was', () => {
        click('p')
        act({ kind: 'style', set: { 'font-size': '20px', color: 'blue' } })
        expect(last().op).toMatchObject({
            op: 'style',
            set: { 'font-size': '20px', color: 'blue' },
            was: { 'font-size': '16px', color: 'red' },
        })
        expect(getComputedStyle(one('p')).fontSize).toBe('20px')
        const styled = last()
        act({ kind: 'hide' })
        expect(one('p').style.display).toBe('none')
        expect(selected()?.target.id).toBe('shard')
        set(last().id, null)
        expect(one('p').style.display).toBe('')
        expect(one('p').style.fontSize).toBe('20px')
        set(styled.id, null)
        expect(document.body.innerHTML).toBe(PAGE)
    })

    it("leave the page's own style, and what its scripts set since, when taken back", () => {
        load('<p style="color: green !important; padding: 5px">Shard it.</p>')
        click('p')
        act({ kind: 'style', set: { color: 'blue', padding: '9px' } })
        one('p').style.width = '300px'
        set(last().id, null)
        const { style } = one('p')
        expect([style.color, style.getPropertyPriority('color')]).toEqual(['green', 'important'])
        expect([style.padding, style.getPropertyPriority('padding')]).toEqual(['5px', ''])
        expect([style.width, style.transition]).toEqual(['300px', ''])
    })

    it('restyle nothing the reader may not, and make no change of a value it had', () => {
        click('#shard')
        const loads = { color: 'url(https://example.test/x)', position: 'fixed' }
        act({ kind: 'style', set: loads })
        act({ kind: 'style', set: { color: '', 'font-size': '16px' } })
        expect(ops()).toHaveLength(0)
        act({ kind: 'style', set: { 'font-size': '18px' } })
        act({ kind: 'style', set: { 'font-size': '16px' } })
        expect(last().op).toBeNull()
        expect(document.body.innerHTML).toBe(PAGE)
        const op = { op: 'style', target: { tag: 'p', index: 1 }, set: loads, was: {} }
        expect(opOf(op)).toBeNull()
    })

    it('move an element among its siblings, told beside the one it now sits before', () => {
        click('li')
        press('ArrowDown', { altKey: true })
        expect(list()).toBe('Two One Three')
        expect(last().op).toMatchObject({ op: 'reorder', target: { index: 0 }, before: { tag: 'li', index: 2 } })
        press('ArrowDown', { altKey: true })
        expect(last().op).toMatchObject({ before: null })
        const { id } = last()
        press('ArrowUp', { altKey: true })
        press('ArrowUp', { altKey: true })
        expect(last()).toMatchObject({ id, op: null })
        expect(document.body.innerHTML).toBe(PAGE)
    })

    it('move back through several moves as they were undone, one act after another', () => {
        const states = [list()]
        const acts: [string, Op | null][][] = []
        const now = new Map<string, Op | null>()
        for (const [item, key, order] of [
            ['One', 'ArrowDown', 'Two One Three'],
            ['Three', 'ArrowUp', 'Two Three One'],
            ['One', 'ArrowUp', 'Two One Three'],
            ['Three', 'ArrowUp', 'Two Three One'],
            ['Three', 'ArrowUp', 'Three Two One'],
            ['One', 'ArrowUp', 'Three One Two'],
        ] as const) {
            ;[...document.querySelectorAll('li')].find((li) => li.textContent === item)?.click()
            const before = ops().length
            press(key, { altKey: true })
            expect(list()).toBe(order)
            const told = ops().slice(before)
            expect(told.map(({ more }) => more === true)).toEqual(told.map((_, i) => i < told.length - 1))
            acts.push(told.map(({ id }) => [id, now.get(id) ?? null]))
            for (const { id, op } of told) {
                now.set(id, op)
            }
            states.push(list())
        }
        // The moves that stand make the same page again in any order.
        const standing = [...now].filter(([, op]) => op)
        for (const order of [standing, standing.toReversed()]) {
            load(PAGE)
            for (const [id, op] of order) {
                set(id, op)
            }
            expect(list()).toBe('Three One Two')
        }
        for (const told of acts.toReversed()) {
            states.pop()
            for (const [id, was] of told.toReversed()) {
                set(id, was)
            }
            expect(list()).toBe(states.at(-1))
        }
        expect(document.body.innerHTML).toBe(PAGE)
    })
})

describe('changes', () => {
    it('name the words as published, whatever moved or changed before them', () => {
        const { now } = makeAll()
        const texts = [...now.values()].flatMap((op) => (op?.op === 'text' ? [op] : []))
        expect(texts.map(({ quote, after }) => [quote.exact, quote.prefix, after])).toEqual([
            ['We should shard', 'ause every miss takes the lock.', 'Shard'],
            ['The', 'Cache report', 'Our'],
        ])
    })

    it('come back on the same page loaded again, and all go, in any order', () => {
        const { html, now } = makeAll()
        load(PAGE)
        for (const [id, op] of now) {
            set(id, op)
        }
        expect(document.body.innerHTML).toBe(html)
        expect(sent.some((message) => message.type === 'edit-missed')).toBe(false)
        for (const id of [...now.keys()].toReversed()) {
            set(id, null)
        }
        expect(document.body.innerHTML).toBe(PAGE)
    })

    it('say they are not on a page without their words', () => {
        const { now } = makeAll()
        load('<p>Another page.</p>')
        const [id = '', op = null] = [...now][0] ?? []
        set(id, op)
        expect(sent).toEqual([{ channel: CHANNEL, type: 'edit-missed', id }])
        expect(document.body.innerHTML).toBe('<p>Another page.</p>')
    })

    it("are put back on what the page's scripts draw again, or said to be gone", () => {
        click('#shard')
        act({ kind: 'style', set: { color: 'blue' } })
        press('Enter')
        typeWords(one('#shard').firstChild, 'We must shard it.')
        press('Enter')
        const again = document.createElement('p')
        again.id = 'shard'
        again.textContent = 'We should shard it.'
        one('#shard').replaceWith(again)
        editing?.touched()
        editing?.settle()
        expect(again.textContent).toBe('We must shard it.')
        expect(again.style.color).toBe('blue')
        again.remove()
        editing?.settle()
        editing?.settle()
        expect(sent.filter((message) => message.type === 'edit-missed')).toHaveLength(2)
    })

    it('leave a passage marked where its words now are', () => {
        click('p')
        press('Enter')
        typeWords(one('p').firstChild, 'Our big cache is ')
        press('Enter')
        expect(place('slow under load')).toBe('slow under load')
        expect(place('cache is slow')).toBe('cache is slow')
        expect(place('The cache')).toBe('Our big cache')
        expect(place('We should shard it. One')).toContain('We should shard it.')
        expect(place('Our big')).toBeUndefined()
    })

    it('leave a passage a move parted marked in its first element alone', () => {
        load('<p>One here.</p><p>Second one.</p><p>Third.</p><p>Last.</p>')
        const both = 'here. Second one'
        click('p')
        press('ArrowDown', { altKey: true })
        expect(place(both)).toBe('here.')
        press('ArrowDown', { altKey: true })
        expect(place(both)).toBe('here.')
        press('ArrowUp', { altKey: true })
        press('ArrowUp', { altKey: true })
        click('p + p')
        press('ArrowDown', { altKey: true })
        expect(place(both)).toBe('here.')
        // Whole again, beside what was moved.
        press('ArrowUp', { altKey: true })
        click('p:last-child')
        press('ArrowUp', { altKey: true })
        expect(place(both)).toBe('here.Second one')
    })

    it('know where a passage is once words are being typed in, before any changed', () => {
        load('<p>We should\n        shard the cache today.</p>')
        click('p')
        press('Enter')
        typeWords(one('p').firstChild, 'We should\n       shard the cache today.')
        expect(ops()).toHaveLength(0)
        expect(place('today.')).toBe('today.')
    })

    it("are never on a map's page", () => {
        const kit = globalThis as { LouvreMap?: object }
        kit.LouvreMap = {}
        load(PAGE)
        click('#shard')
        set('text-1', { op: 'hide', target: { tag: 'p', index: 0, id: '', classes: [], quote: null, label: null } })
        expect(selected()).toBeNull()
        expect(sent).toEqual([{ channel: CHANNEL, type: 'edit-missed', id: 'text-1' }])
        delete kit.LouvreMap
    })
})
