// The changes that stand on a page a reader edits (REQUIREMENTS U22): each one op (./edits), put on the page and taken
// off it.
//
// The page is always the published one with the changes put on it: making, changing, undoing, and redoing one all put
// its element back exactly as it was, the same nodes and the same attributes, then apply what stands. Where a word was
// is always read in the page's text as it was before the first change, so ops, and the threads' marks, name the words
// as published however much has moved since. When the page's scripts have drawn some of it again, that text is read
// again from what they drew, as the page would be without the changes that stand.

import { drawWords as drawn, wordsNow } from './draw'
import type { Hidden } from './draw'
import { MAX_VALUE, STYLE_PROPERTIES } from './edits'
import type { Op, OpKind, StyleProperty, Target } from './edits'
import { namesOf, OWN, pickable, textHost } from './targets'
import type { Named } from './targets'
import { collapse, locate, quote, readText } from './text'
import type { Anchor, PageText, View } from './text'
import { keep } from './typing'
import type { Kept } from './typing'
import { changedRun } from './words'
import type { Run } from './words'

/** How many times in a second a change is put back on what the page draws again, so the two never fight. */
const MOST_TRIES = 5
const TRIES_WITHIN = 1000
/**
 * How often one not found for TRIES_WITHIN is looked for from then on, in milliseconds, since that names every element
 * like it. Until then each change of the page is worth a look: one that fights is told by how fast it does.
 */
export const LOOK_EVERY = 200
/** A change just made, for what is kept of how it stands. */
const FRESH = { tries: 0, since: 0, missed: false, away: null, spent: false }
/** A value that may load something, or that hides what it says: no property here needs one. */
export const LOADS = /url\(|\\/iu

/** The values of some of the properties a reader may set. */
export type Styles = Partial<Record<StyleProperty, string>>

/** An op that changes words. */
type TextOp = Extract<Op, { op: 'text' }>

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
    /**
     * Since when what it is on is not found, as while the page filters its list, when it was last looked for, and
     * whether the element it was on was on the page then, with other words; or null.
     */
    away: { since: number; looked: number; there: boolean } | null
    /** Whether the page's scripts took it off each time it was put back, so it is left off until it is set again. */
    spent: boolean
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
    /**
     * Find what the page's scripts drew in place of an element, by what that was named: the words of one being typed in
     * stay where they were in the page as published. Null when it is not there.
     */
    again: (from: Element, target: Target) => Element | null
    /** Start on an element's words: they are kept as published until its change, if one is made, is drawn. */
    open: (host: Element) => void
    /**
     * Read what the words of an element being typed in are now into the change `id`, and return its op, or null. It is
     * named by `target`, as when the edit began: the page's scripts may have taken it off the page since.
     */
    read: (id: string, host: Element, target: Target) => Op | null
    /** Draw an element's words again as its change says, whatever typing left there. */
    close: (host: Element) => void
    /**
     * Put the changes back on what the page's scripts drew again, but for the words of `busy`, being typed in now, and
     * what the browser took out of it to type. Returns the ids of those whose element is newly gone, and of those said
     * to be gone that are back; `moved` hears of each element found again. `later`: some are not looked for again yet,
     * so it is to be called again in LOOK_EVERY.
     */
    settle: (
        busy: Element | null,
        moved: (from: Element, to: Element) => void,
    ) => { gone: string[]; back: string[]; later: boolean }
    /** Hear that the page's nodes or words changed. */
    touched: () => void
    /**
     * Where a passage of the page as published is now: as much of it as is in its first element, when a move parted the
     * rest from it. Null with nothing changed on the page, nor being edited, or when it is not known.
     */
    place: (anchor: Anchor) => Range | null
}

/** An element's words as published, for one whose words are edited. */
interface Words {
    text: string
    /** The same, with where they were on the page. */
    page: PageText
    /** Where they start in the page's text as published, or null for words the page made since. */
    at: number | null
    /** What it held then. */
    kept: Kept
    /** The elements inside it. */
    inside: ReadonlySet<Element>
    /** The words of those the reader hid, as they last were. */
    hidden: Map<Element, string>
}

/** An element's style attribute as the page had it and as it was last left here, and its styles before any change. */
interface Look {
    was: string | null
    wrote: string | null
    computed: Styles
}

/** Keep a page's changes, none yet. */
export function changesOn(doc: Document, moved: () => void): Changes {
    const names = namesOf(doc)
    const changes = new Map<string, Change>()
    const hosts = new Map<Element, Words>()
    const looks = new Map<Element, Look>()
    const orders = new Map<Element, { was: ChildNode[]; moved: Set<Node> }>()
    // Where each change to words that its quote fits more than one place in was made, by what it says.
    const made = new Map<string, number>()
    let published: PageText | null = null

    // The page without the changes that stand, an element being typed in too, whose nodes are left as they are.
    const unchanged = (): View => {
        const nodes = new Map<Node, readonly ChildNode[]>([...orders.keys()].map((parent) => [parent, unmoved(parent)]))
        const texts = new Map<Node, string>()
        for (const { kept } of hosts.values()) {
            for (const [node, inside] of kept.parents) {
                nodes.set(node, inside)
            }
            for (const [text, data] of kept.texts) {
                texts.set(text, data)
            }
        }
        return { nodes: (node) => nodes.get(node) ?? node.childNodes, data: (text) => texts.get(text) ?? text.data }
    }

    // The page's text as published, and its elements: as they were before the first change that stands, or as the
    // page's scripts have drawn them again since.
    const base = (): PageText => published ?? reread()
    const reread = (): PageText => {
        const view = unchanged()
        const elements: Element[] = []
        const walk = (node: Node) => {
            for (const child of view.nodes(node)) {
                if (child instanceof Element && !child.matches(OWN)) {
                    elements.push(child)
                    walk(child)
                }
            }
        }
        walk(doc)
        names.take(elements)
        const page = readText(doc.documentElement, (element) => element.matches(OWN), view)
        published = page
        for (const [host, words] of hosts) {
            words.at = startIn(page, host, words.text)
        }
        return page
    }
    /** The same, read again if the page's scripts have drawn this element since. */
    const baseWith = (element: Element): PageText => {
        const page = base()
        return names.has(element) || !element.isConnected ? page : reread()
    }
    const name = (element: Element): Target => names.name(element, baseWith(element))
    const find = (target: Target, later: boolean, known?: Named): Element | null => {
        const page = base()
        return names.find(target, names.whole(target.tag) ? page : reread(), later, known)
    }
    const on = (element: Element, kind: OpKind): Change | null =>
        [...changes.values()].find((change) => change.element === element && change.op.op === kind) ?? null

    // An element edited already stays one, whatever words it has left.
    const hostOf = (element: Element): Element | null =>
        [...hosts.keys()].find((host) => host.contains(element)) ?? textHost(element)

    const wordsOf = (host: Element): Words => {
        let words = hosts.get(host)
        if (!words) {
            const page = readText(host)
            const { text } = page
            const at = startIn(baseWith(host), host, text)
            const inside = new Set(host.querySelectorAll('*'))
            words = { text, page, at, kept: keep(host), inside, hidden: new Map() }
            hosts.set(host, words)
        }
        return words
    }

    /** The outermost elements the reader hid inside one whose words are edited, but for any with no words. */
    const hiddenIn = (host: Element, { page, text, inside, hidden }: Words): Hidden[] => {
        const all = [...changes.values()].flatMap(({ op, element }) => {
            const span = op.op === 'hide' && inside.has(element) ? page.within(element) : null
            if (!span) {
                return []
            }
            if (host.contains(element)) {
                hidden.set(element, readText(element).text)
            }
            return [{ element, ...span, words: hidden.get(element) ?? text.slice(span.start, span.end) }]
        })
        return all.filter(({ element }) => !all.some((o) => o.element !== element && o.element.contains(element)))
    }

    /**
     * Forget an element's words. If it left the page, which may show it again, they are put back as published first,
     * unless the page's scripts have written others on it since.
     */
    const forget = (host: Element) => {
        const words = hosts.get(host)
        const run = on(host, 'text')?.run
        if (words && !host.isConnected && (!run || readText(host).text === changed(words.text, run))) {
            words.kept.restore()
        }
        hosts.delete(host)
    }

    /** Take what is known of an element's words to the one the page's scripts drew in its place. */
    const carry = (from: Element, to: Element) => {
        if (hosts.has(from) && from !== to) {
            forget(from)
            wordsOf(to)
        }
    }

    /** Put an element's words back, then its change on them, if one stands: false when it could not be put on. */
    const drawWords = (host: Element): boolean => {
        const words = hosts.get(host)
        if (!words) {
            return true
        }
        words.kept.restore()
        const run = on(host, 'text')?.run
        if (!run) {
            hosts.delete(host)
            return true
        }
        return drawn(host, changed(words.text, run), hiddenIn(host, words))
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
                unset(style, look.was ?? '')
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
        for (const change of movesIn(parent)) {
            // The page may have drawn anew only the sibling it sits before.
            if (change.op.op === 'reorder' && change.op.before && change.before?.parentElement !== parent) {
                const sibling = find(change.op.before, false)
                change.before = sibling?.parentElement === parent ? sibling : change.before
            }
        }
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

    /** The children of an element in the order they were published in, though some moved. */
    const unmoved = (parent: Element): ChildNode[] => {
        const { was, moved: before } = orderOf(parent)
        const now = [...parent.childNodes].filter((node) => !before.has(node))
        for (let i = was.length - 1; i >= 0; i--) {
            const node = was[i]
            if (node && before.has(node) && node.parentNode === parent) {
                const next = was.slice(i + 1).find((after) => after.parentNode === parent)
                now.splice(next ? now.indexOf(next) : now.length, 0, node)
            }
        }
        return now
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
            const op: Op | null = needed ? { op: 'reorder', target: name(one), before: before && name(before) } : null
            if (op) {
                changes.set(id, { id, op, element: one, run: null, before, ...FRESH })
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

    /**
     * Forget the elements that left the page and that no change is on now, each put back as published first, since the
     * page may keep it to show again: one that draws a list on a clock would otherwise add to what is kept each time.
     */
    const letGo = () => {
        for (const element of looks.keys()) {
            if (!element.isConnected && !on(element, 'style') && !on(element, 'hide')) {
                drawLook(element)
            }
        }
        for (const parent of orders.keys()) {
            if (!parent.isConnected && movesIn(parent).length === 0) {
                drawOrder(parent)
            }
        }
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
                // Words put in beside an element go outside it while it is hidden, whichever change came first.
                const around = [...hosts].filter(([, words]) => kind === 'hide' && words.inside.has(element))
                for (const [host] of around) {
                    if (!host.matches('[data-louvre-text]')) {
                        drawWords(host)
                    }
                }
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
    const found = (op: Op, later: boolean, known?: Named): Place | null => {
        const element = find(op.target, later, known)
        if (!element) {
            return null
        }
        switch (op.op) {
            case 'text': {
                const words = hostOf(element) === element ? wordsOf(element) : null
                const start = words ? startOf(op.quote, words, base(), made.get(saying(op))) : null
                if (start === null) {
                    if (!on(element, 'text')) {
                        hosts.delete(element)
                    }
                    return null
                }
                return { element, run: { start, end: start + op.quote.exact.length, after: op.after }, before: null }
            }
            case 'reorder': {
                const before = op.before ? find(op.before, later, known) : null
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
        changes.set(id, { id, op, element, run, before, ...FRESH })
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
        name,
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
        again(from, target) {
            const to = find(target, false)
            if (to) {
                carry(from, to)
            }
            return to
        },
        open: (host) => void hiddenIn(host, wordsOf(host)),
        read(id, host, target) {
            const words = wordsOf(host)
            const run = changedRun(words.text, wordsNow(host, words.page, hiddenIn(host, words)))
            if (!run) {
                changes.delete(id)
                return null
            }
            const [page, from] = words.at === null ? [words.text, 0] : [base().text, words.at]
            const op: TextOp = {
                op: 'text',
                target,
                quote: quote(page, from + run.start, from + run.end),
                after: run.after,
            }
            if (fitting(op.quote, words, base()).length > 1) {
                made.set(saying(op), run.start)
            }
            changes.set(id, { id, op, element: host, run, before: null, ...FRESH })
            return op
        },
        close: (host) => void draw(host, 'text'),
        settle(busy, rebound) {
            const [gone, back]: [string[], string[]] = [[], []]
            const say = (change: Change, missed: boolean) => {
                if (change.missed !== missed) {
                    change.missed = missed
                    ;(missed ? gone : back).push(change.id)
                }
            }
            const inside = busy && hosts.get(busy)?.inside
            const lost: Change[] = []
            const now = performance.now()
            let later = false
            // Each is found before any is drawn, since drawing one moves or changes what another is found by.
            for (const change of changes.values()) {
                const { element, run } = change
                const words = hosts.get(element)
                if (
                    element.isConnected &&
                    (!run || element === busy || readText(element).text === changed(words?.text ?? '', run))
                ) {
                    say(change, false)
                    continue
                }
                if (change.spent || inside?.has(element)) {
                    continue
                }
                const { away } = change
                const long = away !== null && now - away.since > TRIES_WITHIN
                if (long && away.there === element.isConnected && now - away.looked < LOOK_EVERY) {
                    later = true
                    continue
                }
                if (now - change.since > TRIES_WITHIN) {
                    change.tries = 0
                    change.since = now
                }
                // Looked for in vain, it was not put back, so the page did not take it off.
                change.spent = !away && ++change.tries > MOST_TRIES
                if (run) {
                    forget(element)
                }
                lost.push(change)
            }
            const known: Named = new Map()
            const again = lost.map((change): [Change, Place | null] => {
                const at = change.spent ? null : found(change.op, false, known)
                const { isConnected: there } = change.element
                change.away = change.spent || at ? null : { since: change.away?.since ?? now, looked: now, there }
                if (at) {
                    rebound(change.element, at.element)
                }
                return [change, at]
            })
            for (const [change, at] of again) {
                const parent = change.op.op === 'reorder' ? at?.element.parentElement : null
                if (parent && orders.has(parent)) {
                    // What was drawn is where it was published, and what else moved there still goes back.
                    const { moved: before } = orderOf(parent)
                    const still = [...parent.childNodes].filter((node) => before.has(node))
                    orders.set(parent, { was: unmoved(parent), moved: new Set(still) })
                }
                Object.assign(change, at)
            }
            for (const [change, at] of again) {
                say(change, !at || !draw(at.element, change.op.op))
            }
            letGo()
            return { gone, back, later }
        },
        touched() {
            if (changes.size === 0 && hosts.size === 0) {
                published = null
            }
        },
        place(anchor) {
            if (changes.size === 0 && hosts.size === 0) {
                return null
            }
            const page = base()
            const start = locate(page.text, anchor)
            if (start === null) {
                return null
            }
            const end = start + anchor.exact.length
            const from = placed(page, hosts, start, false)
            const to = placed(page, hosts, end, true)
            if (!from?.[0].isConnected || !to?.[0].isConnected) {
                return null
            }
            const range = doc.createRange()
            range.setStart(...from)
            const first = parted(page, from[0], to[0], start, end)
            if (first) {
                range.setEnd(first, first.nodeValue?.length ?? first.childNodes.length)
            } else {
                range.setEnd(...to)
            }
            return range
        },
    }
}

/**
 * What holds the first words of a passage from `start` to `end`, between two nodes of the page, when a move parted it:
 * its end now comes before, or other words of the page are in between. Null when it is whole.
 */
function parted(page: PageText, from: Node, to: Node, start: number, end: number): Node | null {
    let first = from
    while (first.parentNode && !first.parentNode.contains(to)) {
        first = first.parentNode
    }
    if (first.contains(to)) {
        return null
    }
    for (let next = first.nextSibling; next; next = next.nextSibling) {
        if (next.contains(to)) {
            return null
        }
        const words = next instanceof Element ? page.within(next) : null
        if (words && (words.end <= start || words.start >= end)) {
            break
        }
    }
    return first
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

/** Take what a change set off an element's style, back to what its style attribute `was`. */
function unset(style: CSSStyleDeclaration, was: string): void {
    const { style: had } = document.createElement('span')
    had.cssText = was
    for (const property of [...STYLE_PROPERTIES, 'transition', 'display']) {
        if (style.getPropertyPriority(property) === 'important') {
            style.removeProperty(property)
            style.setProperty(property, had.getPropertyValue(property), had.getPropertyPriority(property))
        }
    }
}

/** Where an element's words start in a page's text, or null when they are not in it as they are given. */
function startIn(page: PageText, element: Element, words: string): number | null {
    const span = page.within(element)
    return span && page.text.slice(span.start, span.end) === words ? span.start : null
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

/** What a change to words says, to know the same one by. */
function saying({ target: { tag, index }, quote: { exact, prefix, suffix }, after }: TextOp): string {
    return JSON.stringify([tag, index, exact, prefix, suffix, after])
}

/** Each place in an element's words as published that a quote of them is just what would be quoted of. */
function fitting({ exact, prefix, suffix }: Anchor, words: Words, page: PageText): number[] {
    const [text, from] = words.at === null ? [words.text, 0] : [page.text, words.at]
    const places: number[] = []
    for (let at = exact ? words.text.indexOf(exact) : -1; at !== -1; at = words.text.indexOf(exact, at + 1)) {
        const here = quote(text, from + at, from + at + exact.length)
        if (here.prefix === prefix && here.suffix === suffix) {
            places.push(at)
        }
    }
    return places
}

/**
 * Where a quote starts in an element's words as published, or null when it is not in them. One that fits several places
 * is where the change was `made`, or none where that is not known: a guess would put the reader's words elsewhere.
 */
function startOf(anchor: Anchor, words: Words, page: PageText, made: number | undefined): number | null {
    const { exact, prefix, suffix } = anchor
    const places = fitting(anchor, words, page)
    if (places.length > 0) {
        return places.find((place) => places.length === 1 || place === made) ?? null
    }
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
