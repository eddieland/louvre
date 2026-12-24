// Following an artifact's latest version while its page is open (ui/DESIGN.md, "Following"): when an agent publishes
// a new one, the page moves to it, and marks what changed once the reader is not writing, unless they chose a
// version.

import type { Present } from '@/lib/api'

/** How often the page reads the artifact again while an agent says it is revising it, in milliseconds. */
export const REVISING_POLL = 3_000

/** What the page does when a new latest version comes: nothing, mark what changed, only say so, or say so and mark
 *  what changed once the reader has sent or dropped what they are writing. */
export type Follow = 'stay' | 'compare' | 'say' | 'wait'

/** Where the reader is when a version comes. */
export interface Reading {
    /** The latest version before whose changes the reader has seen, or been told of. */
    was: number
    /** The latest version now. */
    now: number
    /** Whether the reader chose a version to read, rather than the latest. */
    pinned: boolean
    /** Whether the reader has words not sent in a comment or a reply, which stay where they are. */
    writing: boolean
}

/** Decide what the page does when the artifact's latest version may have changed. */
export function follow({ was, now, pinned, writing }: Reading): Follow {
    if (now <= was) {
        return 'stay'
    }
    if (pinned) {
        return 'say'
    }
    return writing ? 'wait' : 'compare'
}

/** Whether an agent says it is revising the artifact, a new version coming, and has not gone quiet. */
export function revising(present: readonly Present[]): boolean {
    return present.some((p) => p.activity === 'revising' && !p.quiet)
}
