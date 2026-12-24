import { describe, expect, it } from 'vitest'

import type { Comment, Present, Receipt, Thread } from '@/lib/api'

import { heldBy } from './held'

const AT = '2026-12-23T04:00:00Z'
const NOW = Date.parse('2026-12-23T04:02:00Z')
const agent = (name: string) => ({ id: name, display_name: name, kind: 'agent' as const, on_behalf_of: 'gh:1' })
const here = (name: string, activity: Present['activity'], seen_at = AT): Present => ({
    author: agent(name),
    activity,
    note: '',
    thread_id: null,
    threads: [],
    quiet: false,
    since: AT,
    seen_at,
    expires_at: AT,
})
const comment = (author: Comment['author']): Comment => ({
    id: 'c',
    thread_id: 't',
    author,
    body: '',
    created_at: AT,
    edited_at: null,
    deleted_at: null,
    via: 'web',
})
const thread = (receipt: Partial<Receipt> | null, more: Partial<Thread> = {}): Thread => ({
    id: 't',
    anchor: null,
    place: null,
    anchored_version: 1,
    state: 'open',
    comments: [comment({ id: 'ana', display_name: 'Ana', kind: 'person', on_behalf_of: null })],
    anchor_status: 'found',
    unread: false,
    receipt: receipt && { seen_at: null, working_at: null, done_at: null, left: null, ...receipt },
    ...more,
})
const reached = (held: ReturnType<typeof heldBy>) => held.steps.filter((s) => s.reached).map((s) => s.label)

describe('heldBy', () => {
    it('says who waits for the changes, or that no one does, before any agent has read them', () => {
        expect(heldBy(thread({}), [here('worker', 'waiting')], NOW).said).toBe('worker is waiting for them.')
        expect(heldBy(undefined, [], NOW).said).toBe('No agent is waiting now. One finds them when it next looks.')
    })

    it('names the agent that called last, once one has them', () => {
        const present = [here('reviewer', 'here', '2026-12-23T03:00:00Z'), here('worker', 'revising')]
        const seen = heldBy(thread({ seen_at: AT }), present, NOW)

        expect([seen.said, reached(seen)]).toEqual(['worker has them.', ['Seen']])
        expect(heldBy(thread({ seen_at: AT, working_at: AT }), present, NOW).said).toBe('worker is working on them.')
        expect(heldBy(thread({ seen_at: AT }), [], NOW).said).toBe('An agent has them.')
        const quiet = { ...here('worker', 'revising'), quiet: true }
        expect(heldBy(thread({ seen_at: AT }), [quiet], NOW).said).toBe('An agent has them.')
    })

    it('is done once the thread is resolved, an agent that answered it named', () => {
        const comments = [comment(agent('worker'))]
        const answered = heldBy(thread(null, { comments }), [], NOW)
        const over = heldBy(thread(null, { comments, state: 'resolved' }), [], NOW)

        expect([answered.done, reached(answered), answered.said]).toEqual([
            false,
            ['Seen', 'Working'],
            'worker answered.',
        ])
        expect([over.done, reached(over), over.said]).toEqual([
            true,
            ['Seen', 'Working', 'Done'],
            'worker is done with them.',
        ])
    })

    it('says who left them, and shows no steps that would not move', () => {
        const left = { name: 'worker', read_at: AT, version: null }

        const held = heldBy(thread({ seen_at: AT, left }), [], NOW)

        expect(held.steps).toEqual([])
        expect(held.said).toMatch(/^worker read them at .* and has not answered\./u)

        // One that is replying now has them after all.
        const replying = { ...here('reviewer', 'replying'), threads: ['t'] }
        expect(heldBy(thread({ seen_at: AT, working_at: AT, left }), [replying], NOW).said).toBe(
            'reviewer is working on them.',
        )
    })

    it('names the agent at work on them, not one here that has called since', () => {
        const revising = { ...here('worker', 'revising'), threads: ['t'] }
        const other = here('reviewer', 'reading', '2026-12-18T13:00:00Z')
        expect(heldBy(thread({ seen_at: AT, working_at: AT }), [other, revising], NOW).said).toBe(
            'worker is working on them.',
        )
    })
})
