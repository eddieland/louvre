import { describe, expect, it } from 'vitest'

import { answerOf, fromBridge, MAX_ANSWER, MAX_ERROR_MESSAGE, MAX_LABEL, mapPlaceOf, pageErrorOf } from './protocol'

describe('mapPlaceOf', () => {
    it('reads a feature, a point, and a box, as the map kit reports them', () => {
        expect(mapPlaceOf({ kind: 'feature', id: 'pole-102' })).toEqual({
            kind: 'feature',
            id: 'pole-102',
            coordinates: null,
        })
        expect(mapPlaceOf({ kind: 'point', coordinates: [-9.14, 38.71] })).toEqual({
            kind: 'point',
            id: '',
            coordinates: [-9.14, 38.71],
            accuracy: null,
        })
        expect(mapPlaceOf({ kind: 'box', coordinates: [-9.15, 38.7, -9.13, 38.72] })).toEqual({
            kind: 'box',
            id: '',
            coordinates: [-9.15, 38.7, -9.13, 38.72],
        })
    })

    it('reads a point with how sure a reading of it is, and none that is no number of metres', () => {
        const here = { kind: 'point', coordinates: [-9.14, 38.71] }
        expect(mapPlaceOf({ ...here, accuracy: 12 })).toMatchObject({ accuracy: 12 })
        expect(mapPlaceOf({ ...here, accuracy: -3 })).toMatchObject({ accuracy: null })
        expect(mapPlaceOf({ ...here, accuracy: '12' })).toMatchObject({ accuracy: null })
    })

    it('reads no box with no area, off the earth, or with too few sides', () => {
        expect(mapPlaceOf({ kind: 'box', coordinates: [-9.13, 38.7, -9.15, 38.72] })).toBeNull()
        expect(mapPlaceOf({ kind: 'box', coordinates: [-9.15, 38.7, -9.13, 38.7] })).toBeNull()
        expect(mapPlaceOf({ kind: 'box', coordinates: [-9.15, 38.7, -9.13, 91] })).toBeNull()
        expect(mapPlaceOf({ kind: 'box', coordinates: [-9.15, 38.7] })).toBeNull()
        expect(mapPlaceOf({ kind: 'point', coordinates: [-9.15, 38.7, -9.13, 38.72] })).toBeNull()
    })
})

describe('answerOf', () => {
    it('reads an answer, trimmed, with the passage its question is', () => {
        const anchor = { exact: 'Which first?', prefix: '', suffix: '' }
        expect(answerOf({ question: ' Which first? ', answer: ' Batch ', anchor })).toEqual({
            question: 'Which first?',
            answer: 'Batch',
            anchor,
        })
        expect(answerOf({ question: '', answer: 'Yes', anchor: null })).toEqual({
            question: '',
            answer: 'Yes',
            anchor: null,
        })
    })

    it('reads none that is empty, too long, or not words', () => {
        expect(answerOf({ question: 'Which?', answer: '  ' })).toBeNull()
        expect(answerOf({ question: 'Which?', answer: 'x'.repeat(MAX_ANSWER + 1) })).toBeNull()
        expect(answerOf({ question: 'Which?', answer: 3 })).toBeNull()
    })
})

function selection(selected: object) {
    return fromBridge({ channel: 'louvre:bridge/1', type: 'selection', selected })
}

describe('a selection', () => {
    const at = { top: 1, bottom: 2, left: 3, right: 4 }

    it("reads an element's label, trimmed, and none too long or empty", () => {
        expect(selection({ ...at, anchor: null, place: null, label: ' The drawer ' })).toMatchObject({
            selected: { label: 'The drawer' },
        })
        expect(selection({ ...at, label: 'x'.repeat(MAX_LABEL + 1) })).toMatchObject({ selected: { label: null } })
        expect(selection({ ...at, label: ' ' })).toMatchObject({ selected: { label: null } })
    })
})

function read(message: object) {
    return fromBridge({ channel: 'louvre:bridge/1', ...message })
}

describe('edit mode', () => {
    const target = { tag: 'p', index: 1, id: '', classes: [], quote: null, label: null }

    it('reads a change as an op within its bounds, or as taken back, and nothing else', () => {
        const op = { op: 'hide', target }
        expect(read({ type: 'edit-op', id: 'hide-1', op, more: true })).toMatchObject({ id: 'hide-1', op, more: true })
        expect(read({ type: 'edit-op', id: 'hide-1', op: null })).toEqual({
            channel: 'louvre:bridge/1',
            type: 'edit-op',
            id: 'hide-1',
            op: null,
        })
        expect(read({ type: 'edit-op', id: 'hide-1' })).toBeNull()
        expect(read({ type: 'edit-op', id: 'hide-1', op: { op: 'script', target } })).toBeNull()
        expect(read({ type: 'edit-op', id: 'x'.repeat(129), op })).toBeNull()
        expect(read({ type: 'edit-missed', id: '' })).toBeNull()
        expect(read({ type: 'edit-found', id: 'hide-1', more: true })).toEqual({
            channel: 'louvre:bridge/1',
            type: 'edit-found',
            id: 'hide-1',
        })
        expect(read({ type: 'edit-key', key: 'undo' })).toMatchObject({ key: 'undo' })
        expect(read({ type: 'edit-key', key: 'c' })).toBeNull()
    })

    it('reads what is selected, its words cut to their bound, or that nothing it can use is', () => {
        const picked = {
            target,
            words: 'x'.repeat(MAX_LABEL + 1),
            top: 1,
            bottom: 2,
            left: 3,
            right: 4,
            styles: { color: 'red' },
            can: { text: true, up: 'yes' },
        }
        expect(read({ type: 'edit-selected', picked })).toMatchObject({
            picked: { words: 'x'.repeat(MAX_LABEL), can: { text: true, up: false, down: false } },
        })
        for (const wrong of [{ target: {} }, { top: null }, { styles: { position: 'fixed' } }, { can: null }]) {
            expect(read({ type: 'edit-selected', picked: { ...picked, ...wrong } })).toMatchObject({ picked: null })
        }
    })
})

describe('pageErrorOf', () => {
    it('keeps an error, cutting a long message', () => {
        expect(pageErrorOf({ kind: 'error', message: ' draw is not defined ', where: 'line 1:9' })).toEqual({
            kind: 'error',
            message: 'draw is not defined',
            where: 'line 1:9',
        })
        expect(pageErrorOf({ kind: 'refused', message: 'x'.repeat(MAX_ERROR_MESSAGE + 9) })?.message).toHaveLength(
            MAX_ERROR_MESSAGE,
        )
    })

    it('drops what is not one', () => {
        for (const value of [null, 'oops', { kind: 'warning', message: 'x' }, { kind: 'error', message: '  ' }]) {
            expect(pageErrorOf(value)).toBeNull()
        }
    })
})
