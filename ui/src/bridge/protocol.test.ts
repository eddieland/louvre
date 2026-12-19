import { describe, expect, it } from 'vitest'

import { answerOf, MAX_ANSWER, mapPlaceOf } from './protocol'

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
