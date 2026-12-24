// Who has the changes a reader sent, as the page says it once they are gone from the tray (ui/DESIGN.md, "Editing"):
// from the receipt of the thread that carries them, and from who is at work on the artifact now.

import type { Present, Receipt, Thread } from '@/lib/api'
import { workingOn } from '@/lib/presence'
import { leftSaid, steps } from '@/lib/receipts'
import type { Step } from '@/lib/receipts'

/** Where the changes a reader sent stand. */
export interface Held {
    /** Seen, Working, and Done, as a receipt shows them; none once whoever read them left them. */
    steps: Step[]
    /** Who has them, in a sentence. */
    said: string
    /** Whether an agent is done with them. */
    done: boolean
}

/** Say where the changes sent in `thread` stand; the thread is undefined until the page has read it. */
export function heldBy(thread: Thread | undefined, present: readonly Present[], now: number = Date.now()): Held {
    const receipt = receiptOf(thread)
    const done = receipt.done_at !== null
    const waiting = present.filter((p) => p.activity === 'waiting').map((p) => p.author.display_name)
    const answered = answering(thread)?.author.display_name
    const working = thread ? workingOn(present, thread.id).filter((p) => !p.quiet) : []
    const has = answered ?? lately(working) ?? lately(present) ?? 'An agent'
    const left = done || working.length > 0 || answered !== undefined ? null : receipt.left
    const said = answered !== undefined && !done ? `${answered} answered.` : sentence(receipt, has, waiting)
    if (left) {
        return { steps: [], said: leftSaid(left, 'them', now), done }
    }
    return { steps: steps(receipt, now), said, done }
}

function sentence(receipt: Receipt, has: string, waiting: readonly string[]): string {
    if (receipt.done_at !== null) {
        return `${has} is done with them.`
    }
    if (receipt.working_at !== null) {
        return `${has} is working on them.`
    }
    if (receipt.seen_at !== null) {
        return `${has} has them.`
    }
    return waiting.length > 0
        ? `${waiting.join(' and ')} ${waiting.length === 1 ? 'is' : 'are'} waiting for them.`
        : 'No agent is waiting now. One finds them when it next looks.'
}

/** A thread's receipt. One an agent has the last word in has none, and that word says it was seen and worked on. */
function receiptOf(thread: Thread | undefined): Receipt {
    const answered = answering(thread)?.created_at ?? null
    const read = thread?.receipt ?? { seen_at: answered, working_at: answered, done_at: null, left: null }
    // Resolved by the reader themselves, it is over all the same.
    const over = thread?.state === 'resolved' ? (read.done_at ?? answered ?? read.working_at ?? read.seen_at) : null
    return { ...read, done_at: read.done_at ?? over }
}

function answering(thread: Thread | undefined) {
    const last = thread?.comments.at(-1)
    return last?.author.kind === 'agent' ? last : undefined
}

/** The agent that has most lately called, which is the one that read what waited; none that went quiet. */
function lately(present: readonly Present[]): string | undefined {
    return present.filter((p) => !p.quiet).toSorted((a, b) => b.seen_at.localeCompare(a.seen_at))[0]?.author
        .display_name
}
