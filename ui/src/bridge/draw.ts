// The words of one element a reader edits, read from the page and drawn on it (REQUIREMENTS U22).
//
// An element inside it that the reader hid is still in its words as published, and so in what an op says of them, but
// the reader neither sees nor means it. What was typed beside it is told beside it, never as a change to it, and drawn
// outside it, where it shows.

import { collapse, readText } from './text'
import type { PageText } from './text'
import { changedRuns } from './words'
import type { Run } from './words'

/** An element the reader hid inside one whose words are edited. */
export interface Hidden {
    /** It. */
    element: Element
    /** Where its words start in the other's as published. */
    start: number
    /** Where they end. */
    end: number
    /** What they are now, which typing around it may have taken off the page. */
    words: string
}

/** Read what an element's words are now, those of the hidden ones in it kept where they were: `was` is as published. */
export function wordsNow(host: Element, was: PageText, hidden: readonly Hidden[]): string {
    if (hidden.length === 0) {
        return readText(host).text
    }
    // The words as published that show, and where each of their characters was.
    const { text } = was
    const from: number[] = []
    let seen = ''
    for (let i = 0; i < text.length; i++) {
        const char = text.charAt(i)
        const doubled = char === ' ' && (seen === '' || seen.endsWith(' '))
        if (!doubled && !hidden.some(({ start, end }) => i >= start && i < end)) {
            seen += char
            from.push(i)
        }
    }
    const { text: now } = readText(host, (element) => {
        const one = hidden.find((other) => other.element === element)
        if (!one) {
            return false
        }
        const joined = /\S/u.test(text.charAt(one.start - 1)) && /\S/u.test(text.charAt(one.end))
        return joined ? true : 'space'
    })
    const pointAt = (at: number) => (at > 0 && seen.charAt(at - 1) !== ' ' ? (from[at - 1] ?? 0) + 1 : (from[at] ?? 0))
    const runs = changedRuns(seen.trimEnd(), now).map(({ start, end, after }) =>
        start < end
            ? { start: from[start] ?? 0, end: (from[end - 1] ?? 0) + 1, after }
            : { start: pointAt(start), end: pointAt(start), after },
    )
    for (const { start, end, words } of hidden) {
        // Words typed over a stretch that held it replaced it too.
        if (words !== text.slice(start, end) && !runs.some((run) => run.start < end && run.end > start)) {
            runs.push({ start, end, after: words })
        }
    }
    let said = text
    for (const { start, end, after } of runs.toSorted((a, b) =>
        b.start === a.start ? b.end - a.end : b.start - a.start,
    )) {
        said = said.slice(0, start) + after + said.slice(end)
    }
    return collapse(said)
}

/** Make an element's words, on the page as published, `now`: false when they could not be. */
export function drawWords(host: Element, now: string, hidden: readonly Hidden[]): boolean {
    const page = readText(host)
    for (const run of changedRuns(page.text, now, hidden)) {
        if (!put(page, run, hidden)) {
            return false
        }
    }
    return readText(host).text === now
}

function put(page: PageText, { start, end, after }: Run, hidden: readonly Hidden[]): boolean {
    const hiding = (node: Node) => hidden.find(({ element }) => element.contains(node))?.element
    const range = start < end ? spanning(page, start, end) : insertion(page, start, (node) => !hiding(node))
    if (!range || !(range.startContainer instanceof Text)) {
        return false
    }
    const { startContainer: node, startOffset: offset, endContainer: last } = range
    const inside = hiding(node)
    if (start === end && inside) {
        const [left, right] = [page.text.slice(0, start).trimEnd().length - 1, start + (after.startsWith(' ') ? 1 : 0)]
        const holds = (at: number) => at >= 0 && inside.contains(page.range(at, at + 1)?.startContainer ?? null)
        if (!holds(left) || !holds(right)) {
            // Beside it, not in it. A space too many is one on the page.
            const words = after === after.trim() ? after : ` ${after.trim()} `
            if (holds(left)) {
                inside.after(words)
            } else {
                inside.before(words)
            }
            return true
        }
    }
    if (node === last) {
        node.replaceData(offset, range.endOffset - offset, after)
        return true
    }
    range.deleteContents()
    if (!inside || inside === hiding(last)) {
        node.insertData(offset, after)
    } else if (last instanceof Text && !hiding(last)) {
        last.insertData(0, after)
    } else {
        inside.after(after)
    }
    return true
}

/** The Range of a run of a page's text, with all of the spaces that its first or its last stands for. */
function spanning(page: PageText, start: number, end: number): Range | null {
    const range = page.range(start, end)
    const last = start > 0 && page.text.charAt(start) === ' ' ? page.range(start - 1, start) : null
    const next = page.text.charAt(end - 1) === ' ' ? page.range(end, end + 1) : null
    if (last) {
        range?.setStart(last.endContainer, last.endOffset)
    }
    if (next) {
        range?.setEnd(next.startContainer, next.startOffset)
    }
    return range
}

/**
 * Where to put words in before character `at` of a page's text: beside the word they touch, not in among the spaces;
 * between two characters of one word in two places, in the one that shows, or else in less markup.
 */
function insertion(page: PageText, at: number, shows: (node: Node) => boolean): Range | null {
    const before = at > 0 && page.text.charAt(at - 1) !== ' ' ? page.range(at - 1, at) : null
    const after = before && page.text.charAt(at) === ' ' ? null : page.range(at, at + 1)
    before?.collapse(false)
    after?.collapse(true)
    if (!before || !after) {
        return before ?? after
    }
    const [left, right] = [before.startContainer, after.startContainer]
    const nearer = shows(left) === shows(right) ? depth(left) <= depth(right) : shows(left)
    return nearer ? before : after
}

function depth(node: Node): number {
    let count = 0
    for (let up = node.parentNode; up; up = up.parentNode) {
        count++
    }
    return count
}
