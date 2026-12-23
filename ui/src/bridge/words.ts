// What a reader's typing changed in an element's words, told as the smallest run of whole words that changed
// (REQUIREMENTS U22): an op names it by the words as published, so its agent finds them in its source.

/** The words that changed: where they were, from start to end (exclusive), and what stands there now. */
export interface Run {
    /** The first changed word's start, in the text as it was. */
    start: number
    /** The last changed word's end, in the text as it was. */
    end: number
    /** What they became; empty when they were deleted. */
    after: string
}

/**
 * Find the smallest run of whole words that turns `was` into `now`, both collapsed as an anchor's words are (./text).
 * It is never empty: words only put in are told on the word before them, or after them at the start, which `after`
 * repeats. Null when nothing changed, or when `was` has no words.
 */
export function changedRun(was: string, now: string): Run | null {
    if (was === now || !was) {
        return null
    }
    const before = was.split(' ')
    const after = now ? now.split(' ') : []
    const most = Math.min(before.length, after.length)
    let from = 0
    while (from < most && before[from] === after[from]) {
        from++
    }
    let tail = 0
    while (tail < most - from && before.at(-1 - tail) === after.at(-1 - tail)) {
        tail++
    }
    if (from === before.length - tail) {
        if (from > 0) {
            from--
        } else {
            tail--
        }
    }
    const start = before.slice(0, from).join(' ').length + (from > 0 ? 1 : 0)
    const end = before.slice(0, before.length - tail).join(' ').length
    return { start, end, after: after.slice(from, after.length - tail).join(' ') }
}

/**
 * Every run that changed between `was` and `now`, the last first, to change on the page one by one: the words between
 * two of them, and any markup they are in, are left alone. A run of words only put in is where they go, and empty.
 */
export function changedRuns(was: string, now: string): Run[] {
    const before = was ? was.split(' ') : []
    const after = now ? now.split(' ') : []
    // How many words the rest of both have in common, from each word of one and of the other.
    const common = Array.from({ length: before.length + 1 }, () => new Uint16Array(after.length + 1))
    const at = (i: number, j: number) => common[i]?.[j] ?? 0
    for (let i = before.length - 1; i >= 0; i--) {
        const row = common[i] ?? []
        for (let j = after.length - 1; j >= 0; j--) {
            row[j] = before[i] === after[j] ? at(i + 1, j + 1) + 1 : Math.max(at(i + 1, j), at(i, j + 1))
        }
    }
    const runs: Run[] = []
    let [i, j, offset] = [0, 0, 0]
    while (i < before.length || j < after.length) {
        const start = offset
        const put: string[] = []
        const first = i
        while ((i < before.length || j < after.length) && (before[i] !== after[j] || i === before.length)) {
            if (i < before.length && at(i + 1, j) >= at(i, j + 1)) {
                offset += (before[i] ?? '').length + 1
                i++
            } else {
                put.push(after[j] ?? '')
                j++
            }
        }
        if (i > first) {
            runs.unshift(narrowed(was, { start, end: offset - 1, after: put.join(' ') }))
        } else if (put.length > 0) {
            const last = start > 0
            runs.unshift({
                start: last ? start - 1 : 0,
                end: last ? start - 1 : 0,
                after: last ? ` ${put.join(' ')}` : `${put.join(' ')} `,
            })
        }
        offset += (before[i] ?? '').length + 1
        i++
        j++
    }
    return runs
}

/** Narrow a run to the characters that changed. */
function narrowed(was: string, { start, end, after }: Run): Run {
    let from = start
    let to = end
    let first = 0
    let last = after.length
    while (from < to && first < last && was.charAt(from) === after.charAt(first)) {
        from++
        first++
    }
    while (to > from && last > first && was.charAt(to - 1) === after.charAt(last - 1)) {
        to--
        last--
    }
    return { start: from, end: to, after: after.slice(first, last) }
}
