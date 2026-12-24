import { describe, expect, it } from 'vitest'

import { leftSaid, steps } from './receipts'

const NOW = Date.parse('2026-12-18T12:05:00Z')

describe('receipts', () => {
    it('lights the steps an agent reached, saying when', () => {
        const found = steps({ seen_at: '2026-12-18T12:03:00Z', working_at: null, done_at: null, left: null }, NOW)
        expect(found.map((s) => [s.label, s.reached])).toEqual([
            ['Seen', true],
            ['Working', false],
            ['Done', false],
        ])
        expect(found.map((s) => s.said)).toEqual(['Seen 2 minutes ago', 'Not worked on yet', 'Not done yet'])
    })

    it('says who read a comment and left it, when, and what comes of it, in words that stay true', () => {
        const left = { name: 'worker', read_at: '2026-12-18T12:03:00Z', version: null }

        expect(leftSaid(left, 'this', NOW)).toMatch(
            /^worker read this at \d\d:\d\d and has not answered\. The next agent to ask what waits is given it\.$/u,
        )
        const later = leftSaid({ ...left, version: 3 }, 'them', NOW + 48 * 3600 * 1000)
        expect(later).toMatch(/^worker read them on December 1\d at \d\d:\d\d\. Version III is newer, and/u)
        expect(leftSaid(left, 'this', NOW + 400 * 24 * 3600 * 1000)).toMatch(/ on December 1\d, 2026 at \d\d:\d\d /u)
        expect(later).toContain('may answer them. While this is open, the next agent to ask what waits is given them.')
    })
})
