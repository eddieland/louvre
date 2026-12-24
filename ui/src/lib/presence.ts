import type { Present } from '@/lib/api'
import { clock, count } from '@/lib/format'

/** The most agents the presence line names; the rest it counts. */
export const MOST_NAMED = 3

/** The most threads an agent is shown at: at more, it would mark the whole page. */
const MOST_MARKED = 3

/** What each activity is said as, after the agent's name; one at work on a thread names it where it can. */
const DOING: Record<Present['activity'], string> = {
    here: 'is here',
    reading: 'is reading',
    revising: 'is revising this page',
    replying: 'is replying',
    waiting: 'is waiting for your comments',
}

/**
 * Say what an agent present on an artifact is doing, after its name: `is revising this page for thread 2`, or once it
 * has gone quiet, `was revising this page, last seen here at 14:32`. More than one thread, or one with no number shown,
 * is counted; without `numberOf`, at the thread itself, none is named.
 */
export function doing(present: Present, numberOf?: (threadId: string) => number | null): string {
    const [first] = present.threads
    const n = first !== undefined && present.threads.length === 1 ? numberOf?.(first) : null
    const which = typeof n === 'number' ? `thread ${String(n)}` : count(present.threads.length, 'thread')
    const said =
        !numberOf || present.threads.length === 0
            ? DOING[present.activity]
            : `${DOING[present.activity]} ${present.activity === 'replying' ? 'in' : 'for'} ${which}`
    return present.quiet ? `${said.replace(/^is /u, 'was ')}, last seen here at ${clock(present.seen_at)}` : said
}

/**
 * The agents to show at a thread, as at work on it: one at work on many, at those a person wrote in last alone. The
 * line under the toolbar counts them all.
 */
export function workingOn(present: readonly Present[], threadId: string): Present[] {
    return present.filter((p) => p.threads.slice(-MOST_MARKED).includes(threadId))
}

/** Split the agents present into those the line names, any gone quiet last, and how many more it counts. */
export function named(present: readonly Present[]): { shown: Present[]; more: number } {
    const ordered = present.toSorted((a, b) => Number(a.quiet) - Number(b.quiet))
    return { shown: ordered.slice(0, MOST_NAMED), more: Math.max(0, present.length - MOST_NAMED) }
}
