// Which elements a reader may edit, and how an op names one (REQUIREMENTS U22): by its opening words first, as every
// anchor is (REQUIREMENTS L2), then by its tag, which of them it was as the page was loaded, its id, and its classes.

import { MAX_AFTER, MAX_CLASS, MAX_CLASSES, MAX_ID, MAX_OPENING } from './edits'
import type { Target } from './edits'
import { labelOf } from './elements'
import { INLINE, quote, readText } from './text'
import type { PageText } from './text'

/** Louvre's own elements on the page, as main.ts marks them. */
export const OWN = '[data-louvre]'
/** What is never selected: what a page does not show, and the parts of another element that are nothing alone. */
const NEVER =
    'script, style, template, noscript, title, link, meta, base, br, wbr, source, track, param, col, colgroup, ' +
    'option, optgroup, map, area'
/** An element's name as `targetOf` takes one. */
const TAG = /^[a-z][a-z0-9-]{0,31}$/u
/** What words edited in place may hold: inline tags, and what sits in a line as a character does. */
const BLOCKS = `:not(${[...INLINE].join(', ')}, br, wbr, img, svg, svg *)`
/** What holds text that is not words on the page to edit; an op's words cannot tell of a line `pre` breaks. */
const NOT_WORDS = 'pre, svg, textarea, select, iframe, object, canvas, audio, video'
/** What means nothing out of its place among its siblings. */
const FIXED = 'td, th, thead, tbody, tfoot, caption, summary, legend, figcaption'

/** Whether a reader may select this element: one the page shows, and none inside a drawing or of Louvre's own. */
export function pickable(element: Element): boolean {
    const around = element.parentElement
    return (
        around?.closest('body') instanceof Element &&
        TAG.test(element.localName) &&
        !element.matches(NEVER) &&
        !element.closest(OWN) &&
        !around.closest('svg')
    )
}

/** The element a reader pointing at `target` means: it, or the nearest around it that may be selected. */
export function pick(target: Element): Element | null {
    for (let element: Element | null = target; element; element = element.parentElement) {
        if (pickable(element)) {
            return element
        }
    }
    return null
}

/** Whether an element has a box on the page now. */
export function shown(element: Element): boolean {
    return element.isConnected && element.checkVisibility()
}

/**
 * The element whose words are edited in place for a reader editing `element`: the outermost around it that has words of
 * its own beside its inline tags, and no blocks, so one passage is only ever edited as one; or else the one such
 * element inside it, as a table cell's link is. Null when it has blocks, no words, or too many.
 */
export function textHost(element: Element): Element | null {
    let host = outerHost(element)
    if (!host && !element.querySelector(BLOCKS)) {
        const inside = [...element.querySelectorAll('*')].filter((one) => hasWords(one))
        const [first] = inside
        host = first && inside.every((other) => first.contains(other)) ? first : null
    }
    return host && host.textContent.length <= MAX_AFTER ? host : null
}

/** The siblings an element may be moved among, itself with them, in order: none for one that has its place. */
export function siblings(element: Element): Element[] {
    const parent = element.parentElement
    if (!parent || element.matches(FIXED) || outerHost(parent)) {
        return []
    }
    return [...parent.children].filter((child) => child === element || (pickable(child) && shown(child)))
}

/** What `find` named a page's elements, by their tag, as long as the page's text is the one they were named in. */
export type Named = Map<string, { text: PageText; named: ReadonlyMap<Element, Target> }>

/** Names the page's elements, and finds them by those names. */
export interface Names {
    /** Name an element, its words quoted from `text`, the page's as published. */
    name: (element: Element, text: PageText) => Target
    /**
     * Find the element a target names, by its opening words, and by which of its tag's it was where those are not
     * enough. On a `later` version than the one it was named on, that says nothing, so only words, a label, or an id
     * that no other element has will do. Several looked for with nothing drawn in between share what is `known`.
     */
    find: (target: Target, text: PageText, later: boolean, known?: Named) => Element | null
    /** Take these as the page's elements as published, in order, to name elements by which of them they were. */
    take: (elements: readonly Element[]) => void
    /** Whether an element is one of those. */
    has: (element: Element) => boolean
    /** Whether every element of a tag on the page now is, so one named by where it was can be found. */
    whole: (tag: string) => boolean
}

/** Name a page's elements, once `take` says which they are. */
export function namesOf(doc: Document): Names {
    let published: ReadonlySet<Element> = new Set()
    const tags = new Map<string, Element[]>()
    const now = (tag: string) => [...doc.querySelectorAll(tag)].filter((element) => !element.closest(OWN))
    const asPublished = (tag: string): Element[] => {
        const found = tags.get(tag) ?? [...published].filter((element) => element.localName === tag)
        tags.set(tag, found)
        return found
    }

    // `anew` reads the page's text as it is now: one the page put its first words in since has them there alone.
    const naming = (element: Element, text: PageText, anew: () => PageText): Target => {
        const tag = element.localName
        const page = text.within(element) || !element.textContent.trim() ? text : anew()
        const span = page.within(element)
        const words = span ? quote(page.text, span.start, opening(page.text, span)) : null
        return {
            tag,
            index: Math.max(asPublished(tag).indexOf(element), 0),
            id: element.id.length <= MAX_ID ? element.id : '',
            classes: [...element.classList].filter((one) => one.length <= MAX_CLASS).slice(0, MAX_CLASSES),
            quote: words?.exact ? words : null,
            label: words?.exact ? null : labelOf(element),
        }
    }

    const reading = () => {
        let page: PageText | null = null
        return () => (page ??= readText(doc.documentElement, (element) => element.matches(OWN)))
    }

    const allNamed = (tag: string, text: PageText, known: Named) => {
        const before = known.get(tag)
        if (before?.text === text) {
            return before.named
        }
        const anew = reading()
        const all = now(tag).filter((element) => pickable(element))
        const named = new Map(all.map((element) => [element, naming(element, text, anew)]))
        known.set(tag, { text, named })
        return named
    }

    const find: Names['find'] = (target, text, later, known = new Map()) => {
        const { tag, index, id, classes, quote: words, label } = target
        const named = allNamed(tag, text, known)
        const only = (among: Element[], same: (other: Target) => boolean) =>
            among.filter((element) => {
                const other = named.get(element)
                return other !== undefined && same(other)
            })
        const alike = (other: Target) => other.id === id && other.classes.join(' ') === classes.join(' ')
        let found = only([...named.keys()], (other) => other.quote?.exact === words?.exact && other.label === label)
        if (words) {
            if (found.length > 1) {
                const near = only(found, ({ quote: at }) => at?.prefix === words.prefix && at.suffix === words.suffix)
                // What is beside one drawn again may have changed.
                found = near.length > 0 || later ? near : found
            }
            if (found.length > 1 && later) {
                found = only(found, alike)
            }
            if (found.length === 1) {
                return found[0] ?? null
            }
        } else if (later) {
            found = label || id ? only(found, alike) : []
            return found.length === 1 ? (found[0] ?? null) : null
        } else {
            found = only(found, alike)
        }
        const at = later ? undefined : asPublished(tag)[index]
        return at && found.includes(at) ? at : null
    }

    return {
        name: (element, text) => naming(element, text, reading()),
        find,
        take(elements) {
            published = new Set(elements)
            tags.clear()
        },
        has: (element) => published.has(element),
        whole: (tag) => now(tag).every((element) => published.has(element)),
    }
}

/** The outermost of an element and those around it that has words of its own and no blocks, or null. */
function outerHost(element: Element): Element | null {
    let host: Element | null = null
    for (let up: Element | null = element; up && pickable(up); up = up.parentElement) {
        if (up.querySelector(BLOCKS)) {
            break
        }
        if (hasWords(up)) {
            host = up
        }
    }
    return host
}

/** Whether an element has words of its own, not only in the elements it holds. */
function hasWords(element: Element): boolean {
    return (
        !element.closest(NOT_WORDS) &&
        [...element.childNodes].some((node) => node instanceof Text && node.data.trim() !== '')
    )
}

/** Where the opening words of a span end: at a word's end, within MAX_OPENING. */
function opening(text: string, { start, end }: { start: number; end: number }): number {
    const most = start + MAX_OPENING
    if (end <= most) {
        return end
    }
    const space = text.lastIndexOf(' ', most)
    return space > start ? space : most
}
