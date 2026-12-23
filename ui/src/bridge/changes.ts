// The changes that stand on a page a reader edits (REQUIREMENTS U22): each one op (./edits), put on the page and taken
// off it.
//
// The page is always the published one with the changes put on it: making, changing, undoing, and redoing one all put
// its element back exactly as it was, the same nodes and the same attributes, then apply what stands. Where a word was
// is always read in the page's text as it was before the first change, so ops, and the threads' marks, name the words
// as published however much has moved since.

import { MAX_VALUE, STYLE_PROPERTIES } from './edits'
import type { Op, OpKind, StyleProperty, Target } from './edits'
import { namesOf, pickable, textHost } from './targets'
import { collapse, locate, quote, readText } from './text'
import type { Anchor, PageText } from './text'
import { keep } from './typing'
import { changedRun, changedRuns } from './words'
import type { Run } from './words'

/** How many times in a second a change is put back on what the page draws again, so the two never fight. */
const MOST_TRIES = 5
const TRIES_WITHIN = 1000
/** A value that may load something, or that hides what it says: no property here needs one. */
export const LOADS = /url\(|\\/iu

/** The values of some of the properties a reader may set. */
export type Styles = Partial<Record<StyleProperty, string>>

/** What an op is on, found on the page. */
export interface Place {
    /** Its element. */
    element: Element
    /** For words, the run of the element's words as published that changed; else null. */
    run: Run | null
    /** For a move, the sibling it now sits before, or null for the last. */
    before: Element | null
}

/** A change that stands on the page. */
export interface Change extends Place {
    /** Its id, as Louvre's page knows it. */
    id: string
    /** What it is. */
    op: Op
    /** How many times lately it was put back on an element the page's scripts drew again. */
    tries: number
    /** Since when those are counted. */
    since: number
    /** Whether its element is not on the page now, which Louvre's page was told. */
    missed: boolean
}

/** The changes on a page. */
export interface Changes {
    /** Name an element as an op does, by its words as published. */
    name: (element: Element) => Target
    /** The change of one kind on an element, or null. */
    on: (element: Element, kind: OpKind) => Change | null
    /** An element's styles as the page computes them without the reader's own. */
    styles: (element: Element) => Styles
    /** Make a change stand, and draw it. */
    put: (id: string, op: Op, place: Place) => void
    /**
     * Move an element to just before a sibling, or last for null, and return what that made of the moves among them:
     * its own, and any other that no longer sits where its op said, or now needs none.
     */
    move: (element: Element, before: Element | null, newId: () => string) => { id: string; op: Op | null }[]
    /** Take a change off the page. */
    drop: (id: string) => void
    /** Make a change exactly what Louvre's page says, on what its op names: false when that is not on the page. */
    set: (id: string, op: Op, later: boolean) => boolean
    /** The element whose words are edited in place for a reader editing this one, or null. */
    host: (element: Element) => Element | null
    /** Start on an element's words: they are kept as published until its change, if one is made, is drawn. */
    open: (host: Element) => void
    /** Read what the words of an element being typed in are now into the change `id`, and return its op, or null. */
    read: (id: string, host: Element) => Op | null
    /** Draw an element's words again as its change says, whatever typing left there. */
    close: (host: Element) => void
    /**
     * Put the changes back on what the page's scripts drew again, but for the words of `busy`, being typed in now.
     * Returns the ids of those whose element is newly gone; `moved` hears of each element found again.
     */
    settle: (busy: Element | null, moved: (from: Element, to: Element) => void) => string[]
    /** Hear that the page's nodes or words changed. */
    touched: () => void
    /** Where a passage of the page as published is now, or null with no changes on the page or when it is not known. */
    place: (anchor: Anchor) => Range | null
}

/** An element's words as published, for one whose words are edited. */
interface Words {
    text: string
    /** Where they start in the page's text as published, or null for words the page made since. */
    at: number | null
    restore: () => void
}

/** An element's style attribute as the page had it and as it was last left here, and its styles before any change. */
interface Look {
    was: string | null
    wrote: string | null
    computed: Styles
}

/** Keep a page's changes, none yet, and its elements as they are now to name them by. */
export function changesOn(doc: Document, moved: () => void): Changes {
    const names = namesOf(doc)
    const changes = new Map<string, Change>()
    const hosts = new Map<Element, Words>()
    const looks = new Map<Element, Look>()
    const orders = new Map<Element, { was: ChildNode[]; moved: Set<Node> }>()
    let published: PageText | null = null

    // The page's text as published: as it was before the first change that stands.
    const base = (): PageText =>
        (published ??= readText(doc.documentElement, (element) => element.matches('[data-louvre]')))
    const on = (element: Element, kind: OpKind): Change | null =>
        [...changes.values()].find((change) => change.element === element && change.op.op === kind) ?? null

    // An element edited already stays one, whatever words it has left.
    const hostOf = (element: Element): Element | null =>
        [...hosts.keys()].find((host) => host.contains(element)) ?? textHost(element)

    const wordsOf = (host: Element): Words => {
        let words = hosts.get(host)
        if (!words) {
            const { text } = readText(host)
            const span = base().within(host)
            const at = span && base().text.slice(span.start, span.end) === text ? span.start : null
            words = { text, at, restore: keep(host) }
            hosts.set(host, words)
        }
        return words
    }

    /** Put an element's words back, then its change on them, if one stands: false when it could not be put on. */
    const drawWords = (host: Element): boolean => {
        const words = hosts.get(host)
        if (!words) {
            return true
        }
        words.restore()
        const run = on(host, 'text')?.run
        if (!run) {
            hosts.delete(host)
            return true
        }
        const page = readText(host)
        const now = changed(words.text, run)
        for (const { start, end, after } of changedRuns(words.text, now)) {
            const range = start < end ? spanning(page, start, end) : insertion(page, start)
            if (!range || !(range.startContainer instanceof Text)) {
                return false
            }
            const { startContainer: node, startOffset: offset } = range
            if (node === range.endContainer) {
                node.replaceData(offset, range.endOffset - offset, after)
            } else {
                range.deleteContents()
                node.insertData(offset, after)
            }
        }
        return readText(host).text === now
    }

    const drawLook = (element: Element) => {
        const { style } = element as HTMLElement
        const change = on(element, 'style')
        const hidden = on(element, 'hide')
        const set = change?.op.op === 'style' ? change.op.set : {}
        const look = looks.get(element) ?? {
            was: element.getAttribute('style'),
            wrote: null,
            computed: stylesNow(element),
        }
        if (look.wrote !== null) {
            if (element.getAttribute('style') !== look.wrote) {
                // The page's own scripts set its style since: only what was set here is taken off it.
                for (const property of [...STYLE_PROPERTIES, 'transition', 'display']) {
                    if (style.getPropertyPriority(property) === 'important') {
                        style.removeProperty(property)
                    }
                }
                look.was = element.getAttribute('style') || (look.was === null ? null : '')
            }
            if (look.was === null) {
                element.removeAttribute('style')
            } else {
                element.setAttribute('style', look.was)
            }
        }
        if (!change && !hidden) {
            looks.delete(element)
            return
        }
        for (const property of STYLE_PROPERTIES) {
            const value = set[property]
            if (value && !LOADS.test(value)) {
                style.setProperty(property, value, 'important')
            }
        }
        // A change is seen at once, not eased into, and its computed value read right after is its own.
        style.setProperty('transition', 'none', 'important')
        if (hidden) {
            style.setProperty('display', 'none', 'important')
        }
        look.wrote = element.getAttribute('style')
        looks.set(element, look)
    }

    /**
     * Put the children of an element back in the order they were published in, then make its moves. Each says which
     * sibling it now sits before, so one beside another that moved waits for it: the moves mean the same in any order.
     */
    const drawOrder = (parent: Element) => {
        const { was, moved: before } = orderOf(parent)
        for (let i = was.length - 1; i >= 0; i--) {
            const node = was[i]
            if (node && before.has(node) && node.parentNode === parent) {
                const next = was.slice(i + 1).find((after) => after.parentNode === parent) ?? null
                if (node.nextSibling !== next) {
                    // oxlint-disable-next-line unicorn/prefer-modern-dom-apis -- with none after it, it goes last
                    parent.insertBefore(node, next)
                }
            }
        }
        const again = movesIn(parent)
        const now = new Set<Node>()
        while (again.length > 0) {
            const free = again.findIndex((one) => !again.some((other) => other.element === one.before))
            const [next] = again.splice(Math.max(free, 0), 1)
            if (next) {
                for (const node of insert(parent, next)) {
                    now.add(node)
                }
            }
        }
        if (now.size > 0) {
            orders.set(parent, { was, moved: now })
        } else {
            orders.delete(parent)
        }
    }

    const orderOf = (parent: Element) => orders.get(parent) ?? { was: [...parent.childNodes], moved: new Set<Node>() }
    const movesIn = (parent: Element) =>
        [...changes.values()].filter(({ op, element }) => op.op === 'reorder' && element.parentElement === parent)

    const move = (element: Element, to: Element | null, newId: () => string) => {
        const told: { id: string; op: Op | null }[] = []
        const parent = element.parentElement
        if (!parent) {
            return told
        }
        const { was } = orderOf(parent)
        const now = [...parent.children].filter((child) => pickable(child) && child !== element)
        now.splice(to ? now.indexOf(to) : now.length, 0, element)
        const others = movesIn(parent).filter((other) => other.element !== element)
        const still = new Set(now.filter((child) => child !== element && !others.some((o) => o.element === child)))
        // Whether an element is where it was published among those that never moved, so it needs no move.
        const stayed = (one: Element) => {
            const places = now.filter((child) => child === one || still.has(child)).map((child) => was.indexOf(child))
            return places.every((place, i) => i === 0 || place > (places[i - 1] ?? 0))
        }
        const tell = (id: string, one: Element, needed: boolean) => {
            const before = now[now.indexOf(one) + 1] ?? null
            const op: Op | null = needed
                ? { op: 'reorder', target: names.name(one, base()), before: before && names.name(before, base()) }
                : null
            if (op) {
                changes.set(id, { id, op, element: one, run: null, before, tries: 0, since: 0, missed: false })
            } else {
                changes.delete(id)
                still.add(one)
            }
            told.push({ id, op })
        }
        for (const other of others) {
            const needed = !stayed(other.element)
            if (!needed || other.before !== (now[now.indexOf(other.element) + 1] ?? null)) {
                tell(other.id, other.element, needed)
            }
        }
        const id = on(element, 'reorder')?.id
        tell(id ?? newId(), element, told.some(({ op }) => op !== null) || !stayed(element))
        draw(element, 'reorder')
        return told
    }

    /** Draw one kind of change to an element as the changes now say: false when it could not be. */
    const draw = (element: Element, kind: OpKind): boolean => {
        let done = true
        switch (kind) {
            case 'text': {
                done = drawWords(element)
                break
            }
            case 'style':
            case 'hide': {
                drawLook(element)
                break
            }
            case 'reorder': {
                if (element.parentElement) {
                    drawOrder(element.parentElement)
                }
                break
            }
            default: {
                kind satisfies never
            }
        }
        moved()
        return done
    }

    /** Find what an op is on, as the page is now: its element, and the words or the sibling it names; or null. */
    const found = (op: Op, later: boolean): Place | null => {
        const element = names.find(op.target, base(), later)
        if (!element) {
            return null
        }
        switch (op.op) {
            case 'text': {
                const words = hostOf(element) === element ? wordsOf(element) : null
                const start = words ? startOf(op.quote, words, base()) : null
                if (start === null) {
                    if (!on(element, 'text')) {
                        hosts.delete(element)
                    }
                    return null
                }
                return { element, run: { start, end: start + op.quote.exact.length, after: op.after }, before: null }
            }
            case 'reorder': {
                const before = op.before ? names.find(op.before, base(), later) : null
                const lost = op.before && (!before || before.parentElement !== element.parentElement)
                return lost || before === element ? null : { element, run: null, before }
            }
            case 'style':
            case 'hide': {
                return { element, run: null, before: null }
            }
            default: {
                return op satisfies never
            }
        }
    }

    const stand = (id: string, op: Op, place: Place): boolean => {
        const { element, run, before } = place
        changes.set(id, { id, op, element, run, before, tries: 0, since: 0, missed: false })
        return draw(element, op.op)
    }

    const drop = (id: string) => {
        const change = changes.get(id)
        if (change) {
            changes.delete(id)
            draw(change.element, change.op.op)
        }
    }

    return {
        name: (element) => names.name(element, base()),
        on,
        styles: (element) => looks.get(element)?.computed ?? stylesNow(element),
        put(id, op, place) {
            stand(id, op, place)
        },
        move,
        drop,
        set(id, op, later) {
            const at = found(op, later)
            const last = changes.get(id)
            if (last && (last.element !== at?.element || last.op.op !== op.op)) {
                drop(id)
            }
            if (!at) {
                return false
            }
            const other = on(at.element, op.op)
            if (other && other.id !== id) {
                changes.delete(other.id)
            }
            if (stand(id, op, at)) {
                return true
            }
            drop(id)
            return false
        },
        host: hostOf,
        open: (host) => void wordsOf(host),
        read(id, host) {
            const words = wordsOf(host)
            const run = changedRun(words.text, readText(host).text)
            if (!run) {
                changes.delete(id)
                return null
            }
            const [page, from] = words.at === null ? [words.text, 0] : [base().text, words.at]
            const op: Op = {
                op: 'text',
                target: names.name(host, base()),
                quote: quote(page, from + run.start, from + run.end),
                after: run.after,
            }
            changes.set(id, { id, op, element: host, run, before: null, tries: 0, since: 0, missed: false })
            return op
        },
        close: (host) => void draw(host, 'text'),
        settle(busy, rebound) {
            const gone: string[] = []
            for (const change of changes.values()) {
                const { element, op, run, id } = change
                const words = hosts.get(element)?.text ?? ''
                if (
                    element.isConnected &&
                    (!run || element === busy || readText(element).text === changed(words, run))
                ) {
                    change.missed = false
                    continue
                }
                if (run) {
                    hosts.delete(element)
                }
                const now = performance.now()
                if (now - change.since > TRIES_WITHIN) {
                    change.tries = 0
                    change.since = now
                }
                change.tries++
                const at = change.tries <= MOST_TRIES ? found(op, false) : null
                if (at) {
                    if (op.op === 'reorder' && at.element.parentElement) {
                        orders.delete(at.element.parentElement)
                    }
                    Object.assign(change, at)
                    rebound(element, at.element)
                }
                if (at && draw(at.element, op.op)) {
                    change.missed = false
                } else if (!change.missed) {
                    change.missed = true
                    gone.push(id)
                }
            }
            return gone
        },
        touched() {
            if (changes.size === 0 && hosts.size === 0) {
                published = null
            }
        },
        place(anchor) {
            if (changes.size === 0) {
                return null
            }
            const page = base()
            const start = locate(page.text, anchor)
            if (start === null) {
                return null
            }
            const from = placed(page, hosts, start, false)
            const to = placed(page, hosts, start + anchor.exact.length, true)
            if (!from?.[0].isConnected || !to?.[0].isConnected) {
                return null
            }
            const range = doc.createRange()
            range.setStart(...from)
            range.setEnd(...to)
            return range
        },
    }
}

/** An element's values now of the properties a reader may set, but for one too long to tell. */
export function stylesNow(element: Element): Styles {
    const computed = getComputedStyle(element)
    const styles: Styles = {}
    for (const property of STYLE_PROPERTIES) {
        const value = computed.getPropertyValue(property)
        if (value && value.length <= MAX_VALUE) {
            styles[property] = value
        }
    }
    return styles
}

/** An element's words with a run of them changed. */
function changed(words: string, { start, end, after }: Run): string {
    return collapse(words.slice(0, start) + after + words.slice(end))
}

/**
 * Put an element that moved before its sibling, or last, with the space beside it, so those set in a line stay apart.
 * Returns the nodes moved.
 */
function insert(parent: Element, { element, before }: Place): Node[] {
    const { nextSibling, previousSibling } = element
    const space = [nextSibling, previousSibling].find((node) => node instanceof Text && !node.data.trim())
    const last = [...parent.children].findLast((other) => other !== element && pickable(other))
    const nodes: ChildNode[] = space ? [element, space] : [element]
    if (before?.parentNode === parent) {
        before.before(...nodes)
    } else {
        last?.after(...nodes.toReversed())
    }
    return nodes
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
 * between two characters of one word in two places, in the one in less markup.
 */
function insertion(page: PageText, at: number): Range | null {
    const before = at > 0 && page.text.charAt(at - 1) !== ' ' ? page.range(at - 1, at) : null
    const after = before && page.text.charAt(at) === ' ' ? null : page.range(at, at + 1)
    before?.collapse(false)
    after?.collapse(true)
    return before && (!after || depth(before.startContainer) <= depth(after.startContainer)) ? before : after
}

function depth(node: Node): number {
    let count = 0
    for (let up = node.parentNode; up; up = up.parentNode) {
        count++
    }
    return count
}

/** Where a quote starts in an element's words as published, or null when it is not in them. */
function startOf({ exact, prefix, suffix }: Anchor, words: Words, page: PageText): number | null {
    const at = words.at === null ? null : locate(page.text, { exact, prefix, suffix })
    if (at !== null && words.at !== null && at >= words.at && at + exact.length <= words.at + words.text.length) {
        return at - words.at
    }
    return locate(words.text, { exact, prefix, suffix })
}

/** Where character `at` of the page's text as published is now, whose words may have changed since. */
function placed(page: PageText, hosts: ReadonlyMap<Element, Words>, at: number, end: boolean): [Node, number] | null {
    for (const [host, words] of hosts) {
        const from = words.at ?? Infinity
        const till = from + words.text.length
        if (end ? at > from && at <= till : at >= from && at < till) {
            const now = readText(host)
            if (!now.text) {
                return [host, 0]
            }
            const run = changedRun(words.text, now.text)
            const grown = now.text.length - words.text.length
            let i = at - from
            if (run && i >= run.end) {
                i += grown
            } else if (run && i > run.start) {
                i = end ? Math.max(run.end + grown, run.start) : run.start
            }
            return pointIn(now, i, end)
        }
    }
    return pointIn(page, at, end)
}

function pointIn(page: PageText, at: number, end: boolean): [Node, number] | null {
    const range = end && at > 0 ? page.range(at - 1, at) : page.range(at, at + 1)
    if (!range) {
        return null
    }
    return end && at > 0 ? [range.endContainer, range.endOffset] : [range.startContainer, range.startOffset]
}
