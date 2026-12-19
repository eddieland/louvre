// Following an artifact's latest version while its page is open (ui/DESIGN.md, "Following"): when an agent publishes
// a new one, the page moves to it with what changed marked, unless the reader chose a version or is writing.

import type { Present } from '@/lib/api'

/** How often the page reads the artifact again while an agent says it is revising it, in milliseconds. */
export const REVISING_POLL = 3_000

/** What the page does when a new latest version comes: nothing, move to it comparing, or only say so. */
export type Follow = 'stay' | 'compare' | 'say'

/** Where the reader is when a version comes. */
export interface Reading {
    /** The latest version the page knew of before. */
    was: number
    /** The latest version now. */
    now: number
    /** Whether the reader chose a version to read, rather than the latest. */
    pinned: boolean
    /** Whether the reader is writing a comment, or has a thread open to reply in, which a move would take away. */
    writing: boolean
}

/** Decide what the page does when the artifact's latest version may have changed. */
export function follow({ was, now, pinned, writing }: Reading): Follow {
    if (now <= was) {
        return 'stay'
    }
    return pinned || writing ? 'say' : 'compare'
}

/** Whether an agent says it is revising the artifact, a new version coming. */
export function revising(present: readonly Present[]): boolean {
    return present.some((p) => p.activity === 'revising')
}
