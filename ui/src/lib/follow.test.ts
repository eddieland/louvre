import { describe, expect, it } from 'vitest'

import type { Activity, Present } from './api'
import { follow, revising } from './follow'

function present(activity: Activity): Present {
    return {
        author: { id: 'agent:dev:sam:worker', display_name: 'worker', kind: 'agent', on_behalf_of: 'dev:sam' },
        activity,
        note: '',
        thread_id: null,
        threads: [],
        quiet: false,
        since: '2026-12-18T12:00:00Z',
        seen_at: '2026-12-18T12:00:00Z',
        expires_at: '2026-12-18T12:05:00Z',
    }
}

describe('follow', () => {
    it('stays when no new version came', () => {
        expect(follow({ was: 2, now: 2, pinned: false, writing: false })).toBe('stay')
    })

    it('moves a reader of the latest to the new one, comparing', () => {
        expect(follow({ was: 2, now: 3, pinned: false, writing: false })).toBe('compare')
    })

    it('only says so to a reader who chose a version', () => {
        expect(follow({ was: 2, now: 3, pinned: true, writing: false })).toBe('say')
        expect(follow({ was: 2, now: 3, pinned: true, writing: true })).toBe('say')
    })

    it('waits for a reader who is writing, then compares with the version they saw last', () => {
        expect(follow({ was: 2, now: 3, pinned: false, writing: true })).toBe('wait')
        expect(follow({ was: 2, now: 4, pinned: false, writing: false })).toBe('compare')
    })

    it('knows when an agent is revising', () => {
        expect(revising([present('reading'), present('revising')])).toBe(true)
        expect(revising([present('waiting')])).toBe(false)
    })
})
