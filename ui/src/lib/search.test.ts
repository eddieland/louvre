import { describe, expect, it } from 'vitest'

import { catalogueSearch, holds, MAX_QUERY, originsOf } from './search'

describe('catalogueSearch', () => {
    it('keeps an origin of strings', () => {
        expect(catalogueSearch({ origin: { 'canopy.ticket': 'PAY-142' } })).toEqual({
            origin: { 'canopy.ticket': 'PAY-142' },
        })
    })

    it('drops an origin that is not an object of strings, or has no pair', () => {
        for (const origin of ['PAY-142', ['PAY-142'], null, {}, { 'canopy.ticket': 142 }]) {
            expect(catalogueSearch({ origin })).toEqual({})
        }
        expect(catalogueSearch({})).toEqual({})
    })

    it('keeps words to search for, trimmed, beside an origin', () => {
        expect(catalogueSearch({ q: '  fraud check ', origin: { 'canopy.ticket': 'PAY-142' } })).toEqual({
            origin: { 'canopy.ticket': 'PAY-142' },
            q: 'fraud check',
        })
    })

    it('drops a search that is blank, not words, or too long', () => {
        for (const q of ['', '   ', 142, ['fraud'], 'x'.repeat(MAX_QUERY + 1)]) {
            expect(catalogueSearch({ q })).toEqual({})
        }
    })
})

describe('holds', () => {
    it('holds every pair of the filter, and no other', () => {
        const origin = { repo: 'eddieland/louvre', 'canopy.ticket': 'PAY-142' }
        expect(holds(origin, { repo: 'eddieland/louvre' })).toBe(true)
        expect(holds(origin, { repo: 'eddieland/louvre', 'canopy.ticket': 'PAY-151' })).toBe(false)
        expect(holds({}, { repo: 'eddieland/louvre' })).toBe(false)
    })
})

describe('originsOf', () => {
    it('counts each pair, the most carried first', () => {
        expect(
            originsOf([{ repo: 'eddieland/canopy' }, { repo: 'eddieland/louvre' }, { repo: 'eddieland/louvre' }, {}]),
        ).toEqual([
            { key: 'repo', value: 'eddieland/louvre', artifacts: 2 },
            { key: 'repo', value: 'eddieland/canopy', artifacts: 1 },
        ])
    })

    it('keeps to the most asked for', () => {
        expect(originsOf([{ a: '1' }, { b: '2' }, { c: '3' }], 2).map((o) => o.key)).toEqual(['a', 'b'])
    })
})
