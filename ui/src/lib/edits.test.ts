import { describe, expect, it } from 'vitest'

import { MAX_ID, MAX_OPS } from '@/bridge/edits'
import type { Op, Target } from '@/bridge/edits'

import {
    carry,
    discard,
    EMPTY,
    found,
    FULL,
    keyOf,
    lineOf,
    MAX_NOTE,
    missed,
    MOST_STEPS,
    putBack,
    record,
    redo,
    replay,
    restore,
    restoreSend,
    restyling,
    sameSend,
    save,
    saveSend,
    sent,
    settle,
    TYPING_PAUSE,
    unchanged,
    undo,
    unseenIn,
} from './edits'
import type { Change, Send, Tray } from './edits'
import type { Styles } from './restyle'

const target = (tag: string, index: number, words: string): Target => ({
    tag,
    index,
    id: '',
    classes: [],
    quote: words ? { exact: words, prefix: '', suffix: '' } : null,
    label: null,
})
const HEADING = target('h1', 0, 'Cache report')
const ITEM = target('li', 2, 'Warm the cache')
const rewrite = (after: string, exact = 'slow'): Op => ({
    op: 'text',
    target: HEADING,
    quote: { exact, prefix: '', suffix: '' },
    after,
})
const restyle = (set: Styles, was: Styles): Op => ({ op: 'style', target: HEADING, set, was })
const HIDE: Op = { op: 'hide', target: ITEM }
const move = (moved: Target, before: Target | null): Op => ({ op: 'reorder', target: moved, before })
const LAST: Op = { op: 'reorder', target: ITEM, before: null }

const hide = (given: Partial<Target>): Op => ({ op: 'hide', target: { ...target('img', 0, ''), ...given } })

/** How many of one image's hidings stay behind for another's, on a later version. */
const clashes = (a: Partial<Target>, b: Partial<Target>) =>
    carry(trayOf(['a', hide(a)]), trayOf(['b', hide(b)])).clashed

/** A tray after each op is recorded, a minute between them, so none goes on from another. */
function trayOf(...ops: [string, Op | null][]): Tray {
    let tray = EMPTY
    for (const [i, [id, op]] of ops.entries()) {
        ;({ tray } = record(tray, id, op, i * 60_000))
    }
    return tray
}
/** A tray after "fast" is typed, a key at each of these times. */
function typed(...at: number[]): Tray {
    let tray = EMPTY
    for (const [i, time] of at.entries()) {
        ;({ tray } = record(tray, 'a', rewrite('fast'.slice(0, i + 1)), time))
    }
    return tray
}
const pick = (tray: Tray, set: Styles, at: number) => record(tray, 'a', restyle(set, {}), at).tray
const ids = (tray: Tray) => tray.changes.map(({ id }) => id)

function refuses(): never {
    throw new Error('refused')
}

/** A storage that keeps what it is given in memory. */
function memory() {
    const kept = new Map<string, string>()
    return {
        kept,
        getItem: (key: string) => kept.get(key) ?? null,
        setItem: (key: string, value: string) => void kept.set(key, value),
        removeItem: (key: string) => void kept.delete(key),
    }
}

describe('record', () => {
    it('keeps the changes in the order first made, each as it is now', () => {
        const tray = trayOf(['a', rewrite('fast')], ['b', HIDE], ['a', rewrite('quick')])

        expect(tray.changes).toEqual([
            { id: 'a', op: rewrite('quick') },
            { id: 'b', op: HIDE },
        ])
        expect(tray.past).toHaveLength(3)
    })

    it('forwards nothing to the bridge, which already shows the change', () => {
        expect(record(EMPTY, 'a', HIDE, 0).send).toEqual([])
    })

    it('drops a change typed back to what it was, which undo brings back', () => {
        const tray = trayOf(['a', rewrite('fast')], ['a', null])

        expect(tray.changes).toEqual([])
        expect(undo(tray).tray.changes).toEqual([{ id: 'a', op: rewrite('fast') }])
    })

    it('makes no step of a change already so', () => {
        const tray = trayOf(['a', HIDE])

        expect(record(tray, 'a', { ...HIDE }, 1).tray).toBe(tray)
        expect(record(tray, 'b', null, 1).tray).toBe(tray)

        const styled = trayOf(['a', restyle({ color: 'red', gap: '4px' }, {})])
        expect(record(styled, 'a', restyle({ gap: '4px', color: 'red' }, {}), 1).tray).toBe(styled)
    })

    it('takes no change past the most a patch holds, has the bridge put it back, and says so', () => {
        let tray = EMPTY
        for (let i = 0; i < MAX_OPS; i += 1) {
            ;({ tray } = record(tray, `c${String(i)}`, HIDE, i))
        }
        const over = record(tray, 'over', HIDE, 99)

        expect(over.tray.changes).toHaveLength(MAX_OPS)
        expect(over.send).toEqual([{ type: 'edit-set', id: 'over', op: null }])
        expect(over.said).toBe(FULL)
        // One already in the tray may still change.
        expect(record(tray, 'c0', LAST, 99).tray.changes[0]).toEqual({ id: 'c0', op: LAST })
    })

    it('keeps a change on the element it was first told of, whatever is said of it later', () => {
        const aimed: Target = { ...ITEM, index: 0, id: 'x', classes: ['run this'], quote: null }
        const tray = trayOf(['a', rewrite('fast')])

        // The same words on another element would look no different, so it is no change at all.
        expect(record(tray, 'a', { ...rewrite('fast'), target: aimed }, 9e6).tray).toBe(tray)
        const next = record(tray, 'a', { ...rewrite('quick'), target: aimed }, 9e6).tray
        expect(next.changes).toEqual([{ id: 'a', op: rewrite('quick') }])
        // Nor when it was taken back between.
        const back = record(putBack(tray, 'a').tray, 'a', { op: 'hide', target: aimed }, 9e6).tray
        expect(back.changes).toEqual([{ id: 'a', op: { op: 'hide', target: HEADING } }])
    })

    it('keeps a bounded number of steps, however many times the page says a change changed', () => {
        let tray = EMPTY
        for (let i = 0; i <= MOST_STEPS + 5; i += 1) {
            ;({ tray } = record(tray, 'a', i % 2 === 0 ? HIDE : LAST, i))
        }

        expect(tray.past).toHaveLength(MOST_STEPS)
    })
})

describe('one act told as several changes', () => {
    const OTHER = target('li', 0, 'Measure it')
    /** Moving the item, which restates the move of the other, already made. */
    const both = (tray: Tray) => {
        const first = record(tray, 'a', move(OTHER, ITEM), 1, true)
        return { first, done: record(first.tray, 'b', LAST, 2) }
    }

    it('is one step to undo and to redo, told of once it is whole', () => {
        const tray = trayOf(['a', move(OTHER, null)])
        const { first, done } = both(tray)

        expect(first.tray.changes).toBe(tray.changes)
        expect(first.said).toBe('')
        expect(done.tray.changes).toEqual([
            { id: 'a', op: move(OTHER, ITEM) },
            { id: 'b', op: LAST },
        ])
        expect(done.send).toEqual([])
        expect(done.said).toBe('Moved a list item, “Warm the cache” to the end.')
        expect(done.tray.past).toHaveLength(2)

        const undone = undo(done.tray)
        expect(undone.tray.changes).toEqual(tray.changes)
        expect(undone.send).toEqual([
            { type: 'edit-set', id: 'b', op: null },
            { type: 'edit-set', id: 'a', op: move(OTHER, null) },
        ])
        expect(redo(undone.tray).tray.changes).toEqual(done.tray.changes)
        // The next change is an act of its own.
        expect(record(done.tray, 'c', HIDE, 3).tray.past).toHaveLength(3)
    })

    it('is refused whole by a tray that is full', () => {
        let tray = trayOf(['a', move(OTHER, null)])
        for (let i = 1; i < MAX_OPS; i += 1) {
            ;({ tray } = record(tray, `c${String(i)}`, HIDE, i))
        }
        const { done } = both(tray)

        expect(done.tray.changes).toEqual(tray.changes)
        expect(done.tray.past).toBe(tray.past)
        expect(done.send).toEqual([
            { type: 'edit-set', id: 'b', op: null },
            { type: 'edit-set', id: 'a', op: move(OTHER, null) },
        ])
        expect(done.said).toBe(FULL)
    })

    it('ends by itself when the page never ends it', () => {
        let tray = EMPTY
        for (let i = 0; i <= MAX_OPS * 3; i += 1) {
            ;({ tray } = record(tray, 'a', i % 2 === 0 ? HIDE : LAST, i, true))
            expect(tray.held.length).toBeLessThanOrEqual(MAX_OPS)
        }

        expect(tray.changes).toHaveLength(1)
    })
})

describe('typing', () => {
    it('is one step while it goes on, however long it lasts', () => {
        const tray = typed(0, 900, 1800, 2700)

        expect(tray.past).toHaveLength(1)
        expect(undo(tray).tray.changes).toEqual([])
        expect(redo(undo(tray).tray).tray.changes).toEqual([{ id: 'a', op: rewrite('fast') }])
    })

    it('begins another step after a pause, another change, an undo, or the edit ending', () => {
        expect(typed(0, TYPING_PAUSE).past).toHaveLength(2)

        const elsewhere = record(record(typed(0), 'b', HIDE, 10).tray, 'a', rewrite('fas'), 20)
        expect(elsewhere.tray.past).toHaveLength(3)

        const ended = record(settle(typed(0)), 'a', rewrite('fas'), 10)
        expect(ended.tray.past).toHaveLength(2)

        const undone = record(undo(typed(0, 5000)).tray, 'a', rewrite('fas'), 5010)
        expect(undone.tray.past).toHaveLength(2)
    })

    it('leaves no step when it comes back to where it began', () => {
        const back = record(typed(0, 100), 'a', null, 200)

        expect(back.tray.past).toEqual([])
        expect(back.tray.changes).toEqual([])
        expect(record(back.tray, 'a', rewrite('f'), 300).tray.past).toHaveLength(1)
    })

    it('says that it began, and not each key', () => {
        const first = record(EMPTY, 'a', rewrite('f'), 0)

        expect(first.said).toBe('Rewrote a heading.')
        expect(record(first.tray, 'a', rewrite('fa'), 10).said).toBe(first.said)
    })

    it('says of a color dragged through only that it is changing, the same each time', () => {
        const first = record(EMPTY, 'a', restyle({ color: 'red' }, {}), 0)
        const second = record(first.tray, 'a', restyle({ color: 'tan' }, {}), 10)

        expect(first.said).toBe('Restyled a heading, “Cache report”: text color.')
        expect(second.said).toBe(first.said)
    })

    it('leaves no step of a color dragged back to where it began', () => {
        const red = pick(EMPTY, { color: 'red' }, 0)
        const back = record(pick(settle(red), { color: 'tan' }, 10), 'a', restyle({ color: 'red' }, {}), 20)

        expect(back.tray.past).toEqual(red.past)
        expect(back.said).toBe('Restyled a heading, “Cache report”: text color.')
    })

    it('counts dragging through one color as typing, and any other restyling as a step each', () => {
        const dragged = pick(pick(pick(EMPTY, { color: 'red' }, 0), { color: 'tan' }, 10), { color: 'navy' }, 20)
        expect(dragged.past).toHaveLength(1)
        expect(pick(dragged, { color: 'navy', 'background-color': 'tan' }, 30).past).toHaveLength(2)

        const bigger = pick(pick(EMPTY, { 'font-size': '44px' }, 0), { 'font-size': '48px' }, 10)
        expect(bigger.past).toHaveLength(2)
    })
})

describe('undo and redo', () => {
    it('send the bridge the change as it was, and as it became', () => {
        const tray = trayOf(['a', rewrite('fast')], ['a', rewrite('quick')])
        const undone = undo(tray)
        const twice = undo(undone.tray)

        expect(undone.send).toEqual([{ type: 'edit-set', id: 'a', op: rewrite('fast') }])
        expect(twice.send).toEqual([{ type: 'edit-set', id: 'a', op: null }])
        expect(twice.tray.changes).toEqual([])
        expect(redo(twice.tray).send).toEqual([{ type: 'edit-set', id: 'a', op: rewrite('fast') }])
        expect(redo(redo(twice.tray).tray).tray.changes).toEqual(tray.changes)
    })

    it('do nothing with nothing to do', () => {
        expect(undo(EMPTY)).toEqual({ tray: EMPTY, send: [], said: '' })
        expect(redo(EMPTY)).toEqual({ tray: EMPTY, send: [], said: '' })
    })

    it('lose what was undone once something else is changed', () => {
        const undone = undo(trayOf(['a', HIDE])).tray

        expect(record(undone, 'b', LAST, 1).tray.future).toEqual([])
    })

    it('say what they did', () => {
        const undone = undo(trayOf(['a', HIDE]))

        expect(undone.said).toBe('Undid: hid a list item, “Warm the cache”.')
        expect(redo(undone.tray).said).toBe('Did again: hid a list item, “Warm the cache”.')
    })
})

describe('putting back', () => {
    it('puts one change back, and undo returns it to its place', () => {
        const tray = trayOf(['a', rewrite('fast')], ['b', HIDE], ['c', LAST])
        const done = putBack(tray, 'a')

        expect(ids(done.tray)).toEqual(['b', 'c'])
        expect(done.send).toEqual([{ type: 'edit-set', id: 'a', op: null }])
        expect(done.said).toBe('Put back the words of a heading, “Cache report”.')
        // Two changes of one element are told apart, or the second is not heard.
        expect(putBack(trayOf(['b', restyle({ color: 'red' }, {})]), 'b').said).toBe(
            'Put back the style of a heading, “Cache report”.',
        )
        expect(putBack(trayOf(['b', LAST]), 'b').said).toBe('Put back the place of a list item, “Warm the cache”.')
        expect(undo(done.tray).tray.changes).toEqual(tray.changes)
        expect(putBack(tray, 'none').tray).toBe(tray)
    })

    it('discards every change, the newest first, as one step that undo takes back in the order made', () => {
        const tray = trayOf(['a', rewrite('fast')], ['b', HIDE], ['c', LAST])
        const done = discard(tray)

        expect(done.tray.changes).toEqual([])
        expect(done.send.map(({ id, op }) => [id, op])).toEqual([
            ['c', null],
            ['b', null],
            ['a', null],
        ])
        expect(done.said).toBe('Put back 3 changes.')

        const back = undo(done.tray)
        expect(back.tray.changes).toEqual(tray.changes)
        expect(back.send).toEqual(replay(tray))
        expect(redo(back.tray).tray.changes).toEqual([])
        expect(discard(EMPTY).tray).toBe(EMPTY)
    })

    it('finds the restyling of an element, and of no other', () => {
        const tray = trayOf(['a', rewrite('fast')], ['b', restyle({ color: 'red' }, {})])

        expect(restyling(tray, HEADING)).toBe('b')
        expect(restyling(tray, { ...HEADING, index: 1 })).toBeNull()
        expect(restyling(tray, ITEM)).toBeNull()
        // Taken to a later version, it is of the element with its words, wherever that is now.
        expect(restyling(carry(tray).to, { ...HEADING, index: 1 })).toBe('b')
    })
})

describe('missed', () => {
    it('keeps a change the page has no element for, until it changes again', () => {
        const tray = missed(trayOf(['a', HIDE], ['b', LAST]), 'a')

        expect(tray.missed).toEqual(['a'])
        expect(ids(tray)).toEqual(['a', 'b'])
        expect(missed(tray, 'a')).toBe(tray)
        expect(missed(tray, 'none')).toBe(tray)
        expect(putBack(tray, 'a').tray.missed).toEqual([])
        expect(putBack(tray, 'b').tray.missed).toEqual(['a'])
    })
})

describe('session storage', () => {
    const key = keyOf('art_1', 3)

    it('gives back the changes and the note, and what to send the bridge', () => {
        const storage = memory()
        const tray = trayOf(['a', rewrite('fast')], ['b', HIDE])
        save(storage, key, tray, 'Shorter, please')
        const kept = restore(storage, key)

        expect(kept.tray.changes).toEqual(tray.changes)
        expect(kept.note).toBe('Shorter, please')
        expect(kept.send).toEqual(replay(tray))
        expect(kept.said).toBe('2 changes not yet sent.')
        expect(putBack(kept.tray, 'a').send).toEqual([{ type: 'edit-set', id: 'a', op: null }])
        expect(restore(storage, keyOf('art_1', 4)).tray).toEqual(EMPTY)
    })

    it('keeps nothing of a tray with nothing in it', () => {
        const storage = memory()
        save(storage, key, trayOf(['a', HIDE]), '')
        save(storage, key, EMPTY, '')

        expect(storage.kept.size).toBe(0)
    })

    it('reads back only what is a change, once each, and no more than a patch holds', () => {
        const storage = memory()
        const good = { id: 'a', op: HIDE }
        const bad = [
            { id: '', op: HIDE },
            { id: 'x'.repeat(MAX_ID + 1), op: HIDE },
            { id: 'b', op: { op: 'style', target: HEADING, set: { position: 'fixed' }, was: {} } },
            { id: 7, op: HIDE },
            null,
            good,
        ]
        storage.setItem(key, JSON.stringify({ changes: [good, ...bad], note: 'n'.repeat(MAX_NOTE + 1) }))
        expect(restore(storage, key).tray.changes).toEqual([good])
        expect(restore(storage, key).note).toHaveLength(MAX_NOTE)

        const many = Array.from({ length: MAX_OPS + 1 }, (_, i) => ({ id: String(i), op: HIDE }))
        storage.setItem(key, JSON.stringify({ changes: many }))
        expect(restore(storage, key).tray.changes).toHaveLength(MAX_OPS)

        for (const nonsense of ['{', 'null', '[]', '7', '{"changes":7,"note":7}']) {
            storage.setItem(key, nonsense)
            expect(restore(storage, key)).toEqual({ tray: EMPTY, send: [], said: '', note: '' })
        }
    })

    it('goes on without a storage that refuses', () => {
        const storage = { getItem: refuses, setItem: refuses, removeItem: refuses }

        expect(() => save(storage, key, trayOf(['a', HIDE]), '')).not.toThrow()
        expect(restore(storage, key).tray).toEqual(EMPTY)
    })
})

describe('unseenIn', () => {
    it('finds characters that draw nothing in what a change quotes of the page, and none in emoji', () => {
        const quote = { exact: 'fast\u{E0072}\u{E006D}', prefix: '', suffix: '' }
        expect(unseenIn({ op: 'text', target: target('h1', 0, 'Cache report'), quote, after: 'slow' })).toBe(true)
        expect(unseenIn({ op: 'hide', target: target('p', 0, 'Out\u200B of date') })).toBe(true)
        expect(unseenIn({ op: 'reorder', target: ITEM, before: target('li', 0, 'Measure\u2060') })).toBe(true)
        expect(unseenIn({ op: 'hide', target: target('p', 0, 'Done \u2764\uFE0F') })).toBe(false)
        expect(unseenIn(LAST)).toBe(false)
    })
})

describe('lineOf', () => {
    it('says each kind of change by what was done to what, and what became what', () => {
        expect(lineOf(rewrite('fast'))).toEqual({
            label: 'Rewrote a heading',
            words: 'Cache report',
            parts: [{ name: '', was: 'slow', now: 'fast' }],
            said: 'Rewrote a heading, “Cache report”: “slow” to “fast”.',
        })
        // Its own words are said once where they are the ones replaced.
        expect(lineOf(rewrite('Cache plan', 'Cache report'))).toMatchObject({
            words: '',
            said: 'Rewrote a heading: “Cache report” to “Cache plan”.',
        })
        expect(lineOf(rewrite(''))).toMatchObject({
            label: 'Removed words from a heading',
            said: 'Removed words from a heading, “Cache report”: “slow”.',
        })
        expect(
            lineOf(
                restyle({ 'font-weight': '700', 'font-size': '44px' }, { 'font-size': '40px', 'font-weight': '400' }),
            ),
        ).toEqual({
            label: 'Restyled a heading',
            words: 'Cache report',
            parts: [
                { name: 'Size', was: '40px', now: '44px' },
                { name: 'Weight', was: 'regular', now: 'bold' },
            ],
            said: 'Restyled a heading, “Cache report”: size 40px to 44px, weight regular to bold.',
        })
        expect(lineOf(HIDE)).toMatchObject({
            label: 'Hid a list item',
            parts: [{ name: '', was: 'Warm the cache', now: '' }],
        })
        expect(lineOf(LAST)).toMatchObject({
            label: 'Moved a list item',
            words: 'Warm the cache',
            parts: [{ name: 'To the end', was: '', now: '' }],
        })
        expect(lineOf({ op: 'reorder', target: ITEM, before: target('li', 0, 'Measure it') })).toMatchObject({
            parts: [{ name: 'Before a list item', was: '', now: 'Measure it' }],
            said: 'Moved a list item, “Warm the cache” before a list item, “Measure it”.',
        })
    })

    it('names an element it has no word for by its tag, and one with no words by its label or not at all', () => {
        const chart = { ...target('my-chart', 0, ''), label: 'Hits by hour' }

        expect(lineOf({ op: 'hide', target: chart })).toMatchObject({
            label: 'Hid an element (my-chart)',
            parts: [{ was: 'Hits by hour' }],
        })
        expect(lineOf({ op: 'hide', target: target('constructor', 0, '') })).toMatchObject({
            label: 'Hid an element (constructor)',
            parts: [],
            said: 'Hid an element (constructor).',
        })
    })

    it('tells a screen reader only what a step changed, and long passages cut', () => {
        const first = record(EMPTY, 'a', restyle({ 'font-size': '44px' }, { 'font-size': '40px' }), 0)
        const both = restyle(
            { 'font-size': '44px', 'font-weight': '700' },
            { 'font-size': '40px', 'font-weight': '400' },
        )
        const next = record(first.tray, 'a', both, 5000)
        const back = record(next.tray, 'a', restyle({ 'font-weight': '700' }, { 'font-weight': '400' }), 9000)

        expect(next.said).toBe('Restyled a heading, “Cache report”: weight regular to bold.')
        expect(back.said).toBe('Restyled a heading, “Cache report”: size 44px to 40px.')
        expect(lineOf(rewrite('b'.repeat(500))).said.length).toBeLessThan(120)
    })
})

describe('found', () => {
    it('takes back what was said of a change whose element is on the page again', () => {
        const tray = trayOf(['a', HIDE])

        expect(found(missed(tray, 'a'), 'a')).toEqual(tray)
        expect(found(tray, 'a')).toBe(tray)
    })
})

describe('a later version', () => {
    it('takes the changes after those made there, each marked as made on an earlier page, and no undo', () => {
        const there = trayOf(['x', LAST])
        const { to: tray } = carry(trayOf(['a', HIDE], ['b', rewrite('fast')]), there)

        expect(ids(tray)).toEqual(['x', 'a', 'b'])
        expect(tray.past).toEqual([])
        expect(replay(tray)).toEqual([
            { type: 'edit-set', id: 'x', op: LAST },
            { type: 'edit-set', id: 'a', op: HIDE, later: true },
            { type: 'edit-set', id: 'b', op: rewrite('fast'), later: true },
        ])
    })

    it('marks what names its element as on the earlier page, as undo and redo go back and forth', () => {
        const op = rewrite('fast')
        const again = record(carry(trayOf(['a', op])).to, 'a', rewrite('quick'), 1).tray
        const back = undo(again)

        expect(back.send).toEqual([{ type: 'edit-set', id: 'a', op, later: true }])
        // Changed there, it is still on the element as it was named on the earlier page.
        expect(redo(back.tray).send).toEqual([{ type: 'edit-set', id: 'a', op: rewrite('quick'), later: true }])
    })

    it('is still marked after a reload', () => {
        const storage = memory()
        save(storage, 'k', carry(trayOf(['a', HIDE])).to, '')

        expect(restore(storage, 'k').send).toEqual([{ type: 'edit-set', id: 'a', op: HIDE, later: true }])
    })

    it('takes no more than a patch holds, and leaves the rest where they were', () => {
        const many = Array.from({ length: MAX_OPS }, (_, i): [string, Op] => [`c${String(i)}`, HIDE])
        const { to, from, taken, clashed } = carry(trayOf(...many), trayOf(['x', LAST]))

        expect(to.changes).toHaveLength(MAX_OPS)
        expect(ids(from)).toEqual([`c${String(MAX_OPS - 1)}`])
        expect([taken, clashed]).toEqual([MAX_OPS - 1, 0])
    })

    it('leaves what the later version changes in the same way itself, so an element has one change of a kind', () => {
        const onto = trayOf(['x', rewrite('quick')])
        const { to, from, clashed } = carry(trayOf(['a', rewrite('fast')], ['b', restyle({ color: 'red' }, {})]), onto)

        expect(ids(to)).toEqual(['x', 'b'])
        expect(ids(from)).toEqual(['a'])
        expect(clashed).toBe(1)
    })

    it('knows an element with no words by its label, its id, or its place', () => {
        expect(clashes({ label: 'Load' }, { label: 'Load', index: 3 })).toBe(1)
        expect(clashes({ label: 'Load' }, { label: 'Misses' })).toBe(0)
        expect(clashes({ id: 'load' }, { id: 'load', index: 3 })).toBe(1)
        expect(clashes({}, {})).toBe(1)
        expect(clashes({}, { index: 1 })).toBe(0)
    })
})

describe('unchanged', () => {
    it('is of the very changes shown, so none that came, went, or became another is sent unseen', () => {
        const tray = trayOf(['a', HIDE], ['b', rewrite('fast')])

        expect(unchanged(settle(tray), tray.changes)).toBe(true)
        expect(unchanged(record(tray, 'c', LAST, 9e6).tray, tray.changes)).toBe(false)
        expect(unchanged(record(tray, 'b', rewrite('gone'), 9e6).tray, tray.changes)).toBe(false)
        expect(unchanged(putBack(tray, 'a').tray, tray.changes)).toBe(false)
    })
})

describe('a send', () => {
    const SEND: Send = { key: 'a1', version: 2, note: 'Shorter.', changes: [{ id: 'a', op: HIDE }] }

    it('is kept through a reload until it is answered', () => {
        const storage = memory()
        saveSend(storage, 'k', SEND)
        expect(restoreSend(storage, 'k')).toEqual(SEND)

        saveSend(storage, 'k', null)
        expect(storage.kept.size).toBe(0)
    })

    it('is nothing unless it is read back whole, as what is sent again must be what was sent', () => {
        const storage = memory()
        for (const broken of [
            'null',
            '7',
            '{',
            JSON.stringify({ ...SEND, key: 'a b' }),
            JSON.stringify({ ...SEND, version: '2' }),
            JSON.stringify({ ...SEND, changes: [] }),
            JSON.stringify({ ...SEND, changes: [...SEND.changes, { id: 'b', op: { op: 'run' } }] }),
        ]) {
            storage.setItem('k', broken)
            expect(restoreSend(storage, 'k')).toBeNull()
        }
        expect(() => saveSend({ setItem: refuses, removeItem: refuses }, 'k', SEND)).not.toThrow()
        expect(restoreSend({ getItem: refuses }, 'k')).toBeNull()
    })

    it('is the same again with the same changes, in order, and note, though a reload made each anew', () => {
        const again = { ...SEND, changes: [{ id: 'b', op: structuredClone(HIDE) }] }

        expect(sameSend(SEND, again)).toBe(true)
        expect(sameSend(SEND, { ...again, note: '' })).toBe(false)
        expect(sameSend(SEND, { ...again, version: 3 })).toBe(false)
        expect(sameSend(SEND, { ...again, changes: [{ id: 'a', op: LAST }] })).toBe(false)
        expect(sameSend(SEND, { ...again, changes: [...SEND.changes, { id: 'b', op: LAST }] })).toBe(false)
    })
})

describe('sent', () => {
    it('leaves what was changed since, and nothing sent to undo', () => {
        const before = trayOf(['a', HIDE], ['b', rewrite('fast')])
        const since = record(before, 'b', rewrite('quick'), 9e6).tray

        expect(sent(before, before.changes)).toEqual(EMPTY)
        // Known by what they are: a reload makes each anew.
        expect(sent(before, structuredClone(before.changes) as Change[])).toEqual(EMPTY)
        expect(sent(since, before.changes)).toMatchObject({ changes: [{ id: 'b', op: rewrite('quick') }], past: [] })
    })
})
