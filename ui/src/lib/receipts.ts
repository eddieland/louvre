// A person's comment's receipt, as the margin shows it under the comment (ui/DESIGN.md, "Threads"): seen, working,
// done, each lit once an agent reached it, with when; or who read it and left it, and what comes of it then.

import type { Left, Receipt } from '@/lib/api'
import { ago, moment, roman } from '@/lib/format'

/** One step of a receipt, as shown. */
export interface Step {
    /** Its name: Seen, Working, or Done. */
    label: string
    /** Whether an agent has reached it. */
    reached: boolean
    /** What it says to a screen reader and on hover: `Seen 2 minutes ago`, or `Not seen yet`. */
    said: string
}

/** The steps of a receipt, in order. */
export function steps(receipt: Receipt, now: number = Date.now()): Step[] {
    const step = (label: string, at: string | null, not: string): Step => ({
        label,
        reached: at !== null,
        said: at === null ? not : `${label} ${ago(at, now)}`,
    })
    return [
        step('Seen', receipt.seen_at, 'Not seen yet'),
        step('Working', receipt.working_at, 'Not worked on yet'),
        step('Done', receipt.done_at, 'Not done yet'),
    ]
}

/**
 * Say that an agent read a comment and left it, and that the next one has it, as it would stay true to a reader who
 * comes back to it: `it` is `this`, or `them` for changes made on the page.
 */
export function leftSaid(left: Left, it: 'this' | 'them' = 'this', now: number = Date.now()): string {
    const read = `${left.name} read ${it} ${moment(left.read_at, now)}`
    const given = `next agent to ask what waits is given ${it === 'this' ? 'it' : 'them'}.`
    if (left.version === null) {
        return `${read} and has not answered. The ${given}`
    }
    const may = `Version ${roman(left.version)} came since and may answer ${it === 'this' ? 'it' : 'them'}.`
    return `${read}. ${may} While this is open, the ${given}`
}
