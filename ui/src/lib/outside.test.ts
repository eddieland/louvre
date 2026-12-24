import { describe, expect, it } from 'vitest'

import { outsideSaid, partOf } from './outside'

const at = (top: number) => ({ top, bottom: top + 20 })
const VIEW = { top: 1000, bottom: 1800 }

describe('what a version changed out of view', () => {
    it('is parted by the way to it, the nearest first', () => {
        const places = { a: at(100), b: at(900), c: at(1200), d: at(2000), e: at(3000) }

        expect(partOf(places, ['e', 'c', 'a', 'd', 'b', 'nowhere'], VIEW)).toEqual({
            above: ['b', 'a'],
            within: ['c'],
            below: ['d', 'e'],
        })
    })

    it('counts what an edge of the screen hides as out of it, and a passage longer than the screen as in it', () => {
        const places = { over: at(985), under: at(1760), long: { top: 500, bottom: 2500 } }

        expect(partOf(places, ['over', 'under', 'long'], VIEW)).toEqual({
            above: ['over'],
            within: ['long'],
            below: ['under'],
        })
    })

    it('is said once in each direction, and not at all when there is none', () => {
        expect(outsideSaid({ above: ['a', 'b'], below: ['c'] })).toBe('2 changes above, 1 below')
        expect(outsideSaid({ above: [], below: ['c'] })).toBe('1 change below')
        expect(outsideSaid({ above: [], below: [] })).toBe('')
    })
})
