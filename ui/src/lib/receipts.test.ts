import { describe, expect, it } from 'vitest'

import { steps } from './receipts'

const NOW = Date.parse('2026-12-18T12:05:00Z')

describe('receipts', () => {
    it('lights the steps an agent reached, saying when', () => {
        const found = steps({ seen_at: '2026-12-18T12:03:00Z', working_at: null, done_at: null }, NOW)
        expect(found.map((s) => [s.label, s.reached])).toEqual([
            ['Seen', true],
            ['Working', false],
            ['Done', false],
        ])
        expect(found.map((s) => s.said)).toEqual(['Seen 2 minutes ago', 'Not worked on yet', 'Not done yet'])
    })
})
