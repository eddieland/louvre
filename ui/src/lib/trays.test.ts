import { describe, expect, it, vi } from 'vitest'

import type { Op } from '@/bridge/edits'
import { record } from '@/lib/edits'

import { traysOf } from './trays'

const HIDE: Op = {
    op: 'hide',
    target: { tag: 'p', index: 0, id: '', classes: [], quote: null, label: 'Out of date' },
}

/** A storage that keeps what it is given in memory. */
function memory() {
    const kept = new Map<string, string>()
    return {
        getItem: (key: string) => kept.get(key) ?? null,
        setItem: (key: string, value: string) => void kept.set(key, value),
        removeItem: (key: string) => void kept.delete(key),
    }
}

function refused(): never {
    throw new Error('refused')
}

describe('traysOf', () => {
    it('keeps a tray for each version, and tells who listens until they stop', () => {
        const trays = traysOf('a_1', memory())
        const listener = vi.fn<() => void>()
        const stop = trays.subscribe(listener)

        trays.set(1, { tray: record(trays.get(1).tray, 'a', HIDE, 0).tray })
        stop()
        trays.set(1, { note: 'Shorter.' })

        expect(trays.get(1)).toMatchObject({ tray: { changes: [{ id: 'a', op: HIDE }] }, note: 'Shorter.' })
        expect(trays.get(2).tray.changes).toEqual([])
        expect(listener).toHaveBeenCalledTimes(1)
    })

    it('gives the same tray until it changes, as a store must', () => {
        const trays = traysOf('a_1', memory())

        expect(trays.get(1)).toBe(trays.get(1))
    })

    it('reads back what the tab kept before a reload', () => {
        const storage = memory()
        const before = traysOf('a_1', storage)
        before.set(1, { tray: record(before.get(1).tray, 'a', HIDE, 0).tray, note: 'Shorter.' })

        const after = traysOf('a_1', storage).get(1)

        expect([after.tray.changes, after.note]).toEqual([[{ id: 'a', op: HIDE }], 'Shorter.'])
    })

    it('keeps a send not yet answered through a reload, and tells who listens when it is', () => {
        const storage = memory()
        const send = { key: 'a1', version: 1, note: '', changes: [{ id: 'a', op: HIDE }] }
        traysOf('a_1', storage).hold(send)

        const after = traysOf('a_1', storage)
        const listener = vi.fn<() => void>()
        after.subscribe(listener)
        expect(after.pending()).toEqual(send)
        expect(after.pending()).toBe(after.pending())
        after.hold(null)

        expect(listener).toHaveBeenCalledTimes(1)
        expect(traysOf('a_1', storage).pending()).toBeNull()
    })

    it('works on where the browser refuses the tab its storage', () => {
        const trays = traysOf('a_1', { getItem: refused, setItem: refused, removeItem: refused })

        trays.set(1, { note: 'Shorter.' })

        expect(trays.get(1).note).toBe('Shorter.')
    })
})
