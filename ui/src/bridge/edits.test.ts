import { describe, expect, it } from 'vitest'

import { MAX_AFTER, MAX_CLASSES, MAX_OPENING, MAX_VALUE, opOf, stylesOf, targetOf } from './edits'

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
            { op: 'move', target: HEADING, dx: 12, dy: -4 },
            { op: 'resize', target: HEADING, width: 320, height: null, was: { width: 640, height: 48 } },
            { op: 'hide', target: HEADING },
            { op: 'reorder', target: HEADING, before: null },
            { op: 'reorder', target: HEADING, before: { ...HEADING, tag: 'p', index: 2 } },
            { op: 'value', name: '--accent', after: 'seagreen', was: 'crimson' },
            { op: 'ask', target: HEADING, count: 3, note: 'Punchier' },
            { op: 'pick', target: HEADING, offer: 'var_1', choice: 1, label: 'Shorter' },
        ]
        for (const op of ops) {
            expect(opOf(op)).toEqual(op)
        }
    })

    it('reads none that names no element, sets nothing, or is past a bound', () => {
        expect(opOf({ op: 'hide' })).toBeNull()
        expect(opOf({ op: 'style', target: HEADING, set: {}, was: {} })).toBeNull()
        expect(opOf({ op: 'style', target: HEADING, set: { position: 'fixed' }, was: {} })).toBeNull()
        expect(opOf({ op: 'text', target: HEADING, quote: null, after: 'x' })).toBeNull()
        const quote = { exact: 'slow', prefix: '', suffix: '' }
        expect(opOf({ op: 'text', target: HEADING, quote, after: 'a'.repeat(MAX_AFTER + 1) })).toBeNull()
        expect(opOf({ op: 'move', target: HEADING, dx: Number.NaN, dy: 0 })).toBeNull()
        expect(
            opOf({ op: 'resize', target: HEADING, width: -1, height: null, was: { width: 1, height: 1 } }),
        ).toBeNull()
        expect(opOf({ op: 'value', name: 'accent', after: 'red', was: 'blue' })).toBeNull()
        expect(opOf({ op: 'ask', target: HEADING, count: 9, note: '' })).toBeNull()
        expect(opOf({ op: 'pick', target: HEADING, offer: '', choice: 0, label: '' })).toBeNull()
        expect(opOf({ op: 'script', target: HEADING })).toBeNull()
        expect(opOf(null)).toBeNull()
    })
})
