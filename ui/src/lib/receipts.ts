// A person's comment's receipt, as the margin shows it under the comment (ui/DESIGN.md, "Threads"): seen, working,
// done, each lit once an agent reached it, with when.

import type { Receipt } from '@/lib/api'
import { ago } from '@/lib/format'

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
