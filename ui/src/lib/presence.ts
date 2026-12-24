import type { Present } from '@/lib/api'
import { clock } from '@/lib/format'

/** The most agents the presence line names; the rest it counts. */
export const MOST_NAMED = 3

/** What each activity is said as, after the agent's name; replying names its thread where it can. */
const DOING: Record<Present['activity'], string> = {
    here: 'is here',
    reading: 'is reading',
    revising: 'is revising this page',
    replying: 'is replying',
    waiting: 'is waiting for your comments',
}

/**
 * Say what an agent present on an artifact is doing, after its name: `is revising this page`, or once it has gone
 * quiet, `was revising this page, last heard from here at 14:32`.
 */
export function doing(present: Present, numberOf: (threadId: string) => number | null): string {
    const n = present.activity === 'replying' && present.thread_id !== null ? numberOf(present.thread_id) : null
    const said = n === null ? DOING[present.activity] : `is replying in thread ${String(n)}`
    return present.quiet ? `${said.replace(/^is /u, 'was ')}, last heard from here at ${clock(present.seen_at)}` : said
}

/** The names of the agents replying in a thread, as its note in the margin says they are: none that has gone quiet. */
export function replyingIn(present: readonly Present[], threadId: string): string[] {
    return present
        .filter((p) => p.activity === 'replying' && p.thread_id === threadId && !p.quiet)
        .map((p) => p.author.display_name)
}

/** Split the agents present into those the line names, any gone quiet last, and how many more it counts. */
export function named(present: readonly Present[]): { shown: Present[]; more: number } {
    const ordered = present.toSorted((a, b) => Number(a.quiet) - Number(b.quiet))
    return { shown: ordered.slice(0, MOST_NAMED), more: Math.max(0, present.length - MOST_NAMED) }
}
