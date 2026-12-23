// Direct edits: what a reader changes on an open page, as the bridge reports each change and Louvre's page keeps it in
// a tray until the reader sends them all to the page's agent as one patch (REQUIREMENTS U22).
//
// An op names its element by words first, as every anchor does (REQUIREMENTS L2): its tag, which of the page's
// elements of that tag it is as the page was loaded, its id and classes, and its opening words. An op is declarative:
// it says the whole of one change to one element, so the bridge applies one by putting the element back as it was and
// then making the change, and undoing is the page sending the op before it, or none. The kinds here are the first:
// words, style, hiding, and order. A kind added later (a drag, a resize, an exposed value) is another member of `Op`.
//
// The page's own scripts share the frame's window and can report any op the bridge can. So an op is only ever a line
// in the reader's tray, drawn as text and held to the bounds below, which they send or discard themselves, as an
// answer from the page is (D008): nothing the frame says is posted without the reader's own act.

import type { Anchor } from './text'

/** The most characters of a style's value. */
export const MAX_VALUE = 64
/** The most ops a patch holds, as the server's (louvre.core.edits.MOST_OPS). */
export const MAX_OPS = 50
/** The most characters of the words a `text` op puts in, as many as a passage's. */
export const MAX_AFTER = 4000
/** The most characters of an element's opening words that a target quotes. */
export const MAX_OPENING = 160
/** The most characters of an element's own label, as `MAX_LABEL` in ./protocol. */
export const MAX_TARGET_LABEL = 200
/** The most classes a target names. */
export const MAX_CLASSES = 8
/** The most characters of one class. */
export const MAX_CLASS = 64
/** The most characters of a tag's name. */
export const MAX_TAG = 32
/** The most characters of an id, and of the text either side of a passage. */
export const MAX_ID = 128
/** The CSS properties a `style` op may set: what a reader restyles by hand, and nothing that loads or runs. */
export const STYLE_PROPERTIES = [
    'color',
    'background-color',
    'font-size',
    'font-weight',
    'font-style',
    'text-align',
    'line-height',
    'letter-spacing',
    'padding',
    'margin',
    'border-radius',
    'border-color',
    'border-width',
    'opacity',
    'gap',
] as const

/** One of the properties a `style` op may set. */
export type StyleProperty = (typeof STYLE_PROPERTIES)[number]

/** The element an op is on, named so the page's agent finds it in its source: by words first, never by pixels. */
export interface Target {
    /** Its tag's name, in lower case. */
    tag: string
    /** Which of the page's elements of that tag it is, in document order as the page was loaded, from 0. */
    index: number
    /** Its id, or empty. */
    id: string
    /** Its classes, `MAX_CLASSES` at most. */
    classes: string[]
    /** Its opening words as a passage of the page as published, or null when it has none. */
    quote: Anchor | null
    /** For one with no words, its own label (its alt, aria-label, or title); else null. */
    label: string | null
}

/** Words of an element replaced: `quote` names the words as published, `after` what the reader wrote in their place. */
export interface TextOp {
    /** Always `text`. */
    op: 'text'
    /** The element the words are in. */
    target: Target
    /** The words replaced: the smallest run of whole words that changed, never empty. */
    quote: Anchor
    /** What they became, as they are seen (`seen`); empty when they were deleted. */
    after: string
}

/** An element restyled: every property the reader set on it, and what each was. */
export interface StyleOp {
    /** Always `style`. */
    op: 'style'
    /** The element. */
    target: Target
    /** Each property set, of `STYLE_PROPERTIES`, and its value. */
    set: Partial<Record<StyleProperty, string>>
    /** What each of those was, as the page computed it. */
    was: Partial<Record<StyleProperty, string>>
}

/** An element hidden. */
export interface HideOp {
    /** Always `hide`. */
    op: 'hide'
    /** The element. */
    target: Target
}

/** An element moved among its siblings. */
export interface ReorderOp {
    /** Always `reorder`. */
    op: 'reorder'
    /** The element. */
    target: Target
    /** The sibling it now sits just before, or null when it is now the last. */
    before: Target | null
}

/** One change a reader made to the page. */
export type Op = TextOp | StyleOp | HideOp | ReorderOp

/** The kinds of op, for a tray to label each. */
export type OpKind = Op['op']

/** An element selected in edit mode, as the bridge tells the page of it. */
export interface Picked {
    /** How an op names it. */
    target: Target
    /** Its opening words, for the tray to quote, or its label; empty with neither. */
    words: string
    /** Its top, from the frame document's top. */
    top: number
    /** Its bottom, from the frame document's top. */
    bottom: number
    /** Its left edge, from the frame's left. */
    left: number
    /** Its right edge, from the frame's left. */
    right: number
    /** Its computed value of each of `STYLE_PROPERTIES` the bridge read. */
    styles: Partial<Record<StyleProperty, string>>
    /** What the reader may do to it. */
    can: {
        /** Edit its words in place: it holds text and no blocks. */
        text: boolean
        /** Move it before the sibling above it. */
        up: boolean
        /** Move it after the sibling below it. */
        down: boolean
    }
}

/** What the page asks the bridge to do to the selected element, or to select. */
export type Action =
    | { kind: 'text' }
    | { kind: 'style'; set: Partial<Record<StyleProperty, string>> }
    | { kind: 'hide' }
    | { kind: 'reorder'; by: -1 | 1 }
    | { kind: 'select'; to: 'next' | 'previous' | 'parent' | 'child' | 'none' }

/** The colors the bridge draws its outlines and handles in: the page's tokens, so they follow Louvre's theme. */
export interface EditColors {
    /** What is selected, and its handles. */
    accent: string
    /** A handle's edge. */
    ink: string
    /** A handle's fill. */
    paper: string
}

/** The keys the bridge sends on in edit mode, while the frame has the focus. */
export type EditKey = 'undo' | 'redo' | 'escape'

/** The keys an edit-key message may name. */
export const EDIT_KEYS: readonly EditKey[] = ['undo', 'redo', 'escape']

const TAG = /^[a-z][a-z0-9-]*$/u
/**
 * Characters that draw nothing, or turn others about, as `_UNSEEN` of louvre.core.edits: the page's scripts could write
 * words in them, which the reader would then send unseen as their own. The joiners and the two selectors that emoji
 * and some scripts need are not among them.
 */
const UNSEEN = new RegExp(
    String.raw`[\0-\x08\x0E-\x1F\x7F-\x9F\xAD\u034F\u061C\u115F\u1160\u17B4\u17B5\u180B-\u180F\u200B\u200E\u200F` +
        String.raw`\u202A-\u202E\u2060-\u206F\u3164\uFE00-\uFE0D\uFEFF\uFFA0\uFFF0-\uFFFB\u{1BCA0}-\u{1BCA3}` +
        String.raw`\u{1D173}-\u{1D17A}\u{E0000}-\u{E0FFF}]`,
    'gu',
)

function record(value: unknown): Record<string, unknown> | null {
    return typeof value === 'object' && value !== null && !Array.isArray(value)
        ? (value as Record<string, unknown>)
        : null
}

function finite(value: unknown): value is number {
    return typeof value === 'number' && Number.isFinite(value)
}

function words(value: unknown, most: number): value is string {
    return typeof value === 'string' && value.length <= most
}

/** Words as they are seen: without the characters that draw nothing. */
export function seen(text: string): string {
    return text.replaceAll(UNSEEN, '')
}

/** Read a passage as an op quotes one, or null when it is not one: its words not empty and within `most`. */
export function quoteOf(value: unknown, most: number): Anchor | null {
    const read = record(value)
    if (!read) {
        return null
    }
    const { exact, prefix, suffix } = read
    if (!words(exact, most) || !exact || !words(prefix, MAX_ID) || !words(suffix, MAX_ID)) {
        return null
    }
    return { exact, prefix, suffix }
}

/** Read an op's target as the bridge reports one, or null when it is not one or is past a bound. */
export function targetOf(value: unknown): Target | null {
    const read = record(value)
    if (!read) {
        return null
    }
    const { tag, index, id, classes, quote, label } = read
    if (!words(tag, MAX_TAG) || !TAG.test(tag) || !finite(index) || !Number.isInteger(index) || index < 0) {
        return null
    }
    if (!words(id, MAX_ID) || !Array.isArray(classes) || classes.length > MAX_CLASSES) {
        return null
    }
    const named: string[] = []
    for (const one of classes as unknown[]) {
        if (!words(one, MAX_CLASS) || !one) {
            return null
        }
        named.push(one)
    }
    const quoted = quote === null || quote === undefined ? null : quoteOf(quote, MAX_OPENING)
    if (quote !== null && quote !== undefined && !quoted) {
        return null
    }
    // With words, those name it, and a label beside them would be shown nowhere.
    const said = !quoted && typeof label === 'string' && label.trim() ? label.trim().slice(0, MAX_TARGET_LABEL) : null
    return { tag, index, id, classes: named, quote: quoted, label: said }
}

/** Read the properties a `style` op sets, or null when one is none of `STYLE_PROPERTIES` or its value is too long. */
export function stylesOf(value: unknown): Partial<Record<StyleProperty, string>> | null {
    const read = record(value)
    if (!read) {
        return null
    }
    const set: Partial<Record<StyleProperty, string>> = {}
    for (const [name, to] of Object.entries(read)) {
        const property = STYLE_PROPERTIES.find((known) => known === name)
        if (!property || !words(to, MAX_VALUE)) {
            return null
        }
        set[property] = seen(to)
    }
    return set
}

/** Read an op as the bridge reports one, or null when it is not one or is past a bound. */
export function opOf(value: unknown): Op | null {
    const read = record(value)
    if (!read) {
        return null
    }
    const target = targetOf(read['target'])
    if (!target) {
        return null
    }
    switch (read['op']) {
        case 'text': {
            const quote = quoteOf(read['quote'], MAX_AFTER)
            const { after } = read
            return quote && words(after, MAX_AFTER) ? { op: 'text', target, quote, after: seen(after) } : null
        }
        case 'style': {
            const set = stylesOf(read['set'])
            const before = stylesOf(read['was'])
            if (!set || !before || Object.keys(set).length === 0) {
                return null
            }
            // Of one that is not set, nothing is shown.
            const was = Object.fromEntries(Object.entries(before).filter(([name]) => Object.hasOwn(set, name)))
            return { op: 'style', target, set, was }
        }
        case 'hide': {
            return { op: 'hide', target }
        }
        case 'reorder': {
            const { before } = read
            const sibling = before === null ? null : targetOf(before)
            return before === null || sibling ? { op: 'reorder', target, before: sibling } : null
        }
        default: {
            return null
        }
    }
}
