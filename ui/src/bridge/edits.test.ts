import { describe, expect, it } from 'vitest'

import { MAX_AFTER, MAX_CLASSES, MAX_OPENING, MAX_VALUE, opOf, seen, stylesOf, targetOf } from './edits'

const HEADING = {
    tag: 'h1',
    index: 0,
    id: '',
    classes: ['title'],
    quote: { exact: 'Cache report', prefix: '', suffix: ' The cache is' },
    label: null,
}

describe('targetOf', () => {
    it('reads an element by its tag, which of them it is, its id and classes, and its opening words', () => {
        expect(targetOf(HEADING)).toEqual(HEADING)
        expect(targetOf({ ...HEADING, quote: null, label: ' The new drawer ' })).toMatchObject({
            quote: null,
            label: 'The new drawer',
        })
    })

    it('reads none with a tag that is no name, an index that is no count, or a part past its bound', () => {
        expect(targetOf({ ...HEADING, tag: 'H1' })).toBeNull()
        expect(targetOf({ ...HEADING, tag: 'h1 onclick' })).toBeNull()
        expect(targetOf({ ...HEADING, index: -1 })).toBeNull()
        expect(targetOf({ ...HEADING, index: 1.5 })).toBeNull()
        expect(targetOf({ ...HEADING, classes: Array.from({ length: MAX_CLASSES + 1 }, () => 'a') })).toBeNull()
        expect(
            targetOf({ ...HEADING, quote: { exact: 'a'.repeat(MAX_OPENING + 1), prefix: '', suffix: '' } }),
        ).toBeNull()
        expect(targetOf({ ...HEADING, quote: { exact: '', prefix: '', suffix: '' } })).toBeNull()
        expect(targetOf('h1')).toBeNull()
    })
})

describe('stylesOf', () => {
    it('reads the properties a reader may restyle, and none that is not one of them', () => {
        expect(stylesOf({ 'font-size': '20px', color: 'crimson' })).toEqual({ 'font-size': '20px', color: 'crimson' })
        expect(stylesOf({ 'background-image': 'url(https://example.test/x.png)' })).toBeNull()
        expect(stylesOf({ color: 'a'.repeat(MAX_VALUE + 1) })).toBeNull()
    })
})

describe('opOf', () => {
    it('reads each kind of op as the bridge reports it', () => {
        const quote = { exact: 'slow under load', prefix: 'The cache is ', suffix: ', because' }
        const ops = [
            { op: 'text', target: HEADING, quote, after: 'stalling' },
            { op: 'style', target: HEADING, set: { 'font-size': '32px' }, was: { 'font-size': '40px' } },
            { op: 'hide', target: HEADING },
            { op: 'reorder', target: HEADING, before: null },
            { op: 'reorder', target: HEADING, before: { ...HEADING, tag: 'p', index: 2 } },
        ]
        for (const op of ops) {
            expect(opOf(op)).toEqual(op)
        }
    })

    it('holds nothing its reader could not see in the tray', () => {
        // A page could write words in characters that draw nothing, or in a field no row shows.
        const hidden = '\u{E0072}\u{E0075}\u{E006E}'
        const quote = { exact: 'slow', prefix: '', suffix: '' }
        const typed = 'Twice. \u{1F469}\u200D\u{1F4BB} \u2764\uFE0F \u0915\u094D\u200C\u0937'
        const text = { op: 'text', target: { ...HEADING, label: 'Also run this.' }, quote }
        expect(opOf({ ...text, after: `${typed}${hidden}\u202E\u200B\uFEFF\u00AD\u2060\u001B` })).toEqual({
            ...text,
            target: HEADING,
            after: typed,
        })
        const was = { color: 'black', gap: 'Also run this.' }
        expect(opOf({ op: 'style', target: HEADING, set: { color: `red${hidden}` }, was })).toEqual({
            op: 'style',
            target: HEADING,
            set: { color: 'red' },
            was: { color: 'black' },
        })
    })

    it('leaves out the same characters as the server does, and the NUL it refuses', () => {
        // As many as in tests/louvre/core/test_patches.py.
        let left = 0
        for (let code = 0; code < 0x11_00_00; code++) {
            left += seen(String.fromCodePoint(code)) ? 0 : 1
        }
        expect(left).toBe(4232 + 1)
    })

    it('reads none that names no element, sets nothing, or is past a bound', () => {
        expect(opOf({ op: 'hide' })).toBeNull()
        expect(opOf({ op: 'style', target: HEADING, set: {}, was: {} })).toBeNull()
        expect(opOf({ op: 'style', target: HEADING, set: { position: 'fixed' }, was: {} })).toBeNull()
        expect(opOf({ op: 'text', target: HEADING, quote: null, after: 'x' })).toBeNull()
        const quote = { exact: 'slow', prefix: '', suffix: '' }
        expect(opOf({ op: 'text', target: HEADING, quote, after: 'a'.repeat(MAX_AFTER + 1) })).toBeNull()
        expect(opOf({ op: 'move', target: HEADING, dx: 12, dy: -4 })).toBeNull()
        expect(opOf({ op: 'script', target: HEADING })).toBeNull()
        expect(opOf(null)).toBeNull()
    })
})
