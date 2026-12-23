// Direct edits: what a reader changes on an open page, as the bridge reports each change and Louvre's page keeps it in
// a tray until the reader sends them all to the page's agent as one patch (REQUIREMENTS U22).
//
// An op names its element by words first, as every anchor does (REQUIREMENTS L2): its tag, which of the page's
// elements of that tag it is as the page was loaded, its id and classes, and its opening words. An op is declarative:
// it says the whole of one change to one element, so the bridge applies one by putting the element back as it was and
// then making the change, and undoing is the page sending the op before it, or none.
//
// The page's own scripts share the frame's window and can report any op the bridge can. So an op is only ever a line
// in the reader's tray, drawn as text and held to the bounds below, which they send or discard themselves, as an
// answer from the page is (D008): nothing the frame says is posted without the reader's own act.

import type { Anchor } from './text'

/** The most ops a patch holds, as the server's (louvre.core.edits.MOST_OPS). */
export const MAX_OPS = 50
/** The most characters of the words a `text` op puts in, as many as a passage's. */
export const MAX_AFTER = 4000
/** The most characters of a style's or an exposed value's value. */
export const MAX_VALUE = 64
/** The most characters of a note asking for variants. */
export const MAX_ASK_NOTE = 500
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
/** The most characters of an id, an offer's id, or a variant's label. */
export const MAX_ID = 128
/** The fewest and the most variants a reader asks for. */
export const ASK_COUNTS: readonly [number, number] = [2, 4]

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
    /** What they became; empty when they were deleted. */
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

/** An element dragged from where the page laid it out. */
export interface MoveOp {
    /** Always `move`. */
    op: 'move'
    /** The element. */
    target: Target
    /** How far right, in CSS pixels. */
    dx: number
    /** How far down, in CSS pixels. */
    dy: number
}

/** An element resized. */
export interface ResizeOp {
    /** Always `resize`. */
    op: 'resize'
    /** The element. */
    target: Target
    /** Its new width in CSS pixels, or null when it was not changed. */
    width: number | null
    /** Its new height in CSS pixels, or null when it was not changed. */
    height: number | null
    /** Its size before. */
    was: { width: number; height: number }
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

/** A value the page exposes, a custom property of its root, set with a slider or a swatch. */
export interface ValueOp {
    /** Always `value`. */
    op: 'value'
    /** The custom property's name, starting `--`. */
    name: string
    /** What the reader set it to. */
    after: string
    /** What it was. */
    was: string
}

/** Variants of an element asked of the page's agent (REQUIREMENTS U23). */
export interface AskOp {
    /** Always `ask`. */
    op: 'ask'
    /** The element. */
    target: Target
    /** How many, within `ASK_COUNTS`. */
    count: number
    /** What the reader wants of them, or empty. */
    note: string
}

/** A variant an agent offered, picked by the reader (REQUIREMENTS U23). */
export interface PickOp {
    /** Always `pick`. */
    op: 'pick'
    /** The element. */
    target: Target
    /** The offer's id. */
    offer: string
    /** Which of its variants, from 0. */
    choice: number
    /** The variant's label, for the tray to name it. */
    label: string
}

/** One change a reader made to the page. */
export type Op = TextOp | StyleOp | MoveOp | ResizeOp | HideOp | ReorderOp | ValueOp | AskOp | PickOp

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
        /** Resize it: it is a box, not a run of text. */
        resize: boolean
    }
}

/** A value the page exposes for a reader to tweak: a custom property of its root. */
export interface Exposed {
    /** The custom property's name, starting `--`. */
    name: string
    /** Its value now. */
    value: string
    /** What it is, and so how it is set: a swatch for a color, a slider for a length or a number. */
    kind: 'color' | 'length' | 'number'
    /** A slider's least, in the value's unit; 0 for a color. */
    min: number
    /** A slider's most; 0 for a color. */
    max: number
    /** A slider's step; 0 for a color. */
    step: number
    /** The value's unit, such as `px` or `rem`; empty for a color or a bare number. */
    unit: string
}

/** What the page asks the bridge to do to the selected element, or to select. */
export type Action =
    | { kind: 'text' }
    | { kind: 'style'; set: Partial<Record<StyleProperty, string>> }
    | { kind: 'hide' }
    | { kind: 'reorder'; by: -1 | 1 }
    | { kind: 'value'; name: string; value: string }
    | { kind: 'ask'; count: number; note: string }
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
const NAME = /^--[\w-]+$/u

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
    const said = typeof label === 'string' && label.trim() ? label.trim().slice(0, MAX_TARGET_LABEL) : null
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
        set[property] = to
    }
    return set
}

/** Read an op as the bridge reports one, or null when it is not one or is past a bound. */
export function opOf(value: unknown): Op | null {
    const read = record(value)
    if (!read) {
        return null
    }
    if (read['op'] === 'value') {
        const { name, after, was } = read
        const named = words(name, MAX_CLASS) && NAME.test(name)
        return named && words(after, MAX_VALUE) && words(was, MAX_VALUE) ? { op: 'value', name, after, was } : null
    }
    const target = targetOf(read['target'])
    if (!target) {
        return null
    }
    switch (read['op']) {
        case 'text': {
            const quote = quoteOf(read['quote'], MAX_AFTER)
            const { after } = read
            return quote && words(after, MAX_AFTER) ? { op: 'text', target, quote, after } : null
        }
        case 'style': {
            const set = stylesOf(read['set'])
            const was = stylesOf(read['was'])
            return set && was && Object.keys(set).length > 0 ? { op: 'style', target, set, was } : null
        }
        case 'move': {
            const { dx, dy } = read
            return finite(dx) && finite(dy) ? { op: 'move', target, dx, dy } : null
        }
        case 'resize': {
            const { width, height } = read
            const was = record(read['was'])
            const wide = width === null || (finite(width) && width >= 0)
            const high = height === null || (finite(height) && height >= 0)
            if (!wide || !high || !was || !finite(was['width']) || !finite(was['height'])) {
                return null
            }
            return { op: 'resize', target, width, height, was: { width: was['width'], height: was['height'] } }
        }
        case 'hide': {
            return { op: 'hide', target }
        }
        case 'reorder': {
            const { before } = read
            const sibling = before === null ? null : targetOf(before)
            return before === null || sibling ? { op: 'reorder', target, before: sibling } : null
        }
        case 'ask': {
            const { count, note } = read
            const [least, most] = ASK_COUNTS
            const some = finite(count) && Number.isInteger(count) && count >= least && count <= most
            return some && words(note, MAX_ASK_NOTE) ? { op: 'ask', target, count, note } : null
        }
        case 'pick': {
            const { offer, choice, label } = read
            const which = finite(choice) && Number.isInteger(choice) && choice >= 0
            if (!words(offer, MAX_ID) || !offer || !which || !words(label, MAX_ID)) {
                return null
            }
            return { op: 'pick', target, offer, choice, label }
        }
        default: {
            return null
        }
    }
}
