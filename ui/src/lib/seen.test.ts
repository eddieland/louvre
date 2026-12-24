import { describe, expect, it } from 'vitest'

import { lastSeen, saw } from './seen'

function storage() {
    const kept = new Map<string, string>()
    return {
        getItem: (key: string) => kept.get(key) ?? null,
        setItem: (key: string, value: string) => void kept.set(key, value),
    }
}

function refuse(): never {
    throw new DOMException('refused', 'SecurityError')
}

describe('the version last seen', () => {
    it('is kept for each artifact, and is none before one is seen', () => {
        const kept = storage()
        saw('a_1', 2, kept)
        saw('a_1', 3, kept)

        expect(lastSeen('a_1', kept)).toBe(3)
        expect(lastSeen('a_2', kept)).toBeNull()
    })

    it('is none where the browser keeps nothing', () => {
        const kept = { getItem: refuse, setItem: refuse }
        saw('a_1', 2, kept)

        expect(lastSeen('a_1', kept)).toBeNull()
    })
})
