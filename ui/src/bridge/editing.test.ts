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

describe('selecting', () => {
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
        typeWords(shard.firstChild, 'We must shard it.\u{A0}')
        expect(ops()).toHaveLength(0)
        vi.advanceTimersByTime(100)
        expect(ops()).toHaveLength(1)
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
        expect(ops()).toHaveLength(1)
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
