import { describe, expect, it } from 'vitest'

import { changedRun, changedRuns } from './words'

/** Make a change to words as its op says, and read them back collapsed. */
function made(was: string, now: string): [string, string, string] | null {
    const run = changedRun(was, now)
    if (!run) {
        return null
    }
    const put = was.slice(0, run.start) + run.after + was.slice(run.end)
    return [was.slice(run.start, run.end), run.after, put.split(/\s+/u).filter(Boolean).join(' ')]
}

describe('changedRun', () => {
    it('is the smallest run of whole words that changed', () => {
        expect(made('the cache is slow today', 'the cache is stalling today')).toEqual([
            'slow',
            'stalling',
            'the cache is stalling today',
        ])
        expect(made('one two three four', 'one 2 3 four')).toEqual(['two three', '2 3', 'one 2 3 four'])
        expect(made('one two three', 'one three')).toEqual(['two', '', 'one three'])
        expect(made('one two', '')).toEqual(['one two', '', ''])
    })

    it('tells words only put in on the word beside them', () => {
        expect(made('the cache', 'the slow cache')).toEqual(['the', 'the slow', 'the slow cache'])
        expect(made('the cache', 'the cache is slow')).toEqual(['cache', 'cache is slow', 'the cache is slow'])
        expect(made('cache', 'the cache')).toEqual(['cache', 'the cache', 'the cache'])
        expect(made('a a', 'a a a')).toEqual(['a', 'a a', 'a a a'])
    })

    it('is none when nothing changed, or there was nothing to change', () => {
        expect(changedRun('the cache', 'the cache')).toBeNull()
        expect(changedRun('', 'the cache')).toBeNull()
    })
})

describe('changedRuns', () => {
    it('leaves the words between two changes, and the characters a change keeps, where they are', () => {
        expect(changedRuns('slow under load, because', 'fast under heavy load, be cause')).toEqual([
            { start: 19, end: 19, after: ' ' },
            { start: 10, end: 10, after: ' heavy' },
            { start: 0, end: 4, after: 'fast' },
        ])
        expect(changedRuns('x', 'n x m')).toEqual([
            { start: 1, end: 1, after: ' m' },
            { start: 0, end: 0, after: 'n ' },
        ])
        expect(changedRuns('one two', 'one two')).toEqual([])
        expect(changedRuns('one two', '')).toEqual([{ start: 0, end: 7, after: '' }])
    })

    it('takes the one of two like words that was not kept to be the one gone', () => {
        expect(changedRuns('go go now', 'go now')).toEqual([{ start: 3, end: 5, after: '' }])
        expect(changedRuns('go go now', 'go now', [{ start: 3, end: 5 }])).toEqual([{ start: 0, end: 2, after: '' }])
    })
})
