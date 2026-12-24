import type { Present } from '@/lib/api'
import { clock, count } from '@/lib/format'

/** The most agents the presence line names; the rest it counts. */
export const MOST_NAMED = 3

/** The most threads an agent is shown at; it is at work on the rest unmarked. */
const MOST_MARKED = 3

/** What each activity is said as, after the agent's name; one at work on a thread names it where it can. */
const DOING: Record<Present['activity'], string> = {
    here: 'is here',
    reading: 'is reading',
    revising: 'is revising this page',
    replying: 'is replying',
    waiting: 'is waiting for your comments',
}

/** What an agent that has gone quiet was doing, after its name. */
const WAS: Partial<Record<Present['activity'], string>> = {
    reading: 'was reading',
    revising: 'was revising this page',
    replying: 'was replying',
}

/**
 * Say what an agent present on an artifact is doing, after its name: `is revising this page`. One gone quiet may still
 * be at it, or not: it says when it was last heard from, a time that stands still rather than one that counts up.
 */
export function doing(present: Present, numberOf: (threadId: string) => number | null): string {
    if (present.quiet) {
        return `${WAS[present.activity] ?? 'was here'}, last heard from at ${clock(present.seen_at)}`
    }
    const numbers = present.threads.map(numberOf).filter((n) => n !== null)
    if (numbers.length === 0) {
        return DOING[present.activity]
    }
    const which = numbers.length === 1 ? `thread ${String(numbers[0])}` : count(numbers.length, 'thread')
    return present.activity === 'replying' ? `is replying in ${which}` : `is revising this page for ${which}`
}

/**
 * The agents to show at a thread, as at work on it. One at work on many is shown at the newest few alone, so it does
 * not mark the whole page; the line under the toolbar counts them all.
 */
export function workingOn(present: readonly Present[], threadId: string): Present[] {
    return present.filter((p) => p.threads.slice(-MOST_MARKED).includes(threadId))
}

/** Split the agents present into those the line names and how many more it counts. */
export function named(present: readonly Present[]): { shown: Present[]; more: number } {
    return { shown: present.slice(0, MOST_NAMED), more: Math.max(0, present.length - MOST_NAMED) }
}
