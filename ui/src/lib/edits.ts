// The tray of a reader's direct edits (REQUIREMENTS U22): the changes they made to the open page and have not sent, in
// the order they first made them, with undo and redo. Pure: each function takes the tray and returns the tray after,
// what the bridge must be sent to show it, and what a screen reader is told, so the page only forwards.
//
// What the bridge reports is the page's to say, not the reader's (D008): an op here has been read through `opOf`, and
// is only ever drawn as text. What session storage gives back is read the same way, since anything may have written it.
// Not all of an op is drawn: which of its tag's its element is, its id and classes, and the words either side of a
// passage are sent unseen, as those of a comment's passage are, and are the page's word for the agent to read as such.
// So a change keeps the element it was first told of: one said later to be on another could look the same in its row.

import { MAX_ID, MAX_OPS, opOf, seen } from '@/bridge/edits'
import type { Op, StyleOp, Target, TextOp } from '@/bridge/edits'
import { count } from '@/lib/format'
import { COLORS, differing, propertyWord, valueWord } from '@/lib/restyle'
import type { Styles } from '@/lib/restyle'

/** One change in the tray. */
export interface Change {
    /** The bridge's id for it: one per element and kind of op. */
    id: string
    /** The whole of the change, as it is now. */
    op: Op
}

/** One change put from one state to another, null being the element as published. */
export interface Move {
    /** The change. */
    id: string
    /** What it was. */
    from: Op | null
    /** What it became. */
    to: Op | null
}

/** The reader's pending changes to one version of a page. */
export interface Tray {
    /** The changes, in the order first made. */
    changes: readonly Change[]
    /** What undo takes back, the newest last: each the moves of one act, such as all those discarded together. */
    past: readonly (readonly Move[])[]
    /** What redo does again, the next last. */
    future: readonly (readonly Move[])[]
    /** Every id in `changes`, or that undo or redo may bring back, in the order first made, to return one to it. */
    order: readonly string[]
    /** When the newest step was last typed into, in milliseconds, or null once it is over and the next is its own. */
    typing: number | null
    /** The ids the bridge could not find on the page. */
    missed: readonly string[]
    /** What the bridge has reported of an act it has not yet told the whole of: no part of the tray until it has. */
    held: readonly Told[]
    /** The ops made on an earlier version of the page, whose elements the bridge finds by their words alone. */
    older: readonly Op[]
}

/** One change as the bridge reports it. */
export interface Told {
    /** The change. */
    id: string
    /** What it became, or null when it was taken back. */
    op: Op | null
}

/** What the page sends the bridge so that a change is exactly `op`, null putting its element back. */
export interface EditSet {
    /** Always `edit-set`. */
    type: 'edit-set'
    /** The change. */
    id: string
    /** Its state. */
    op: Op | null
    /** Whether it was made on an earlier version than the one shown. */
    later?: true
}

/** What came of doing something to a tray. */
export interface Done {
    /** The tray after. */
    tray: Tray
    /** What to send the bridge, in order. */
    send: readonly EditSet[]
    /** What to say in the tray's live region, or empty. */
    said: string
}

/** One change in words, for the tray to draw. */
export interface Line {
    /** What was done, and to what: "Rewrote a heading". */
    label: string
    /** The element's own opening words, to say which one it is, or empty where `parts` already shows them. */
    words: string
    /** What was replaced by what. */
    parts: readonly Part[]
    /** The whole of it in one sentence, for a screen reader. */
    said: string
}

/** One thing a change replaced. */
export interface Part {
    /** Which property, for a restyling; else empty. */
    name: string
    /** What it was, or empty. */
    was: string
    /** What it is now, or empty when it is gone. */
    now: string
}

/** What session storage gave back. */
export interface Kept extends Done {
    /** The note the reader was writing. */
    note: string
}

/** One press of Send, as it was sent. */
export interface Send {
    /** Its own key: the server keeps what comes under it once. */
    key: string
    /** The version the changes are to. */
    version: number
    /** The note, as sent. */
    note: string
    /** The changes. */
    changes: readonly Change[]
}

/** What came of taking one version's changes to another. */
export interface Carried {
    /** The later version's tray, with them. */
    to: Tray
    /** The earlier version's, with what stayed. */
    from: Tray
    /** How many were taken. */
    taken: number
    /** How many stayed because the later version's tray has a change of its own to the same thing. */
    clashed: number
}

/** A tray with nothing in it. */
export const EMPTY: Tray = {
    changes: [],
    past: [],
    future: [],
    order: [],
    typing: null,
    missed: [],
    held: [],
    older: [],
}
/** How long typing may pause, in milliseconds, before what follows is its own step to undo. */
export const TYPING_PAUSE = 1000
/** The most steps undo keeps, so that a page that never stops changing cannot fill the reader's memory. */
export const MOST_STEPS = 200
/** The most characters of the note sent with the changes, as the server's (louvre.core.edits.MAX_NOTE). */
export const MAX_NOTE = 2000
/** What the tray says when it can take no more. */
export const FULL = `${String(MAX_OPS)} changes is the most one patch holds. Send these, or put one back, to make more.`

/** A send's key as the server takes one. */
const SEND_KEY = /^[\w-]{1,64}$/u
/** The most characters of any one passage a screen reader is told. */
const SAID = 60
/** What the tray calls an element, by its tag. */
const NAMES: Record<string, string> = {
    a: 'a link',
    article: 'an article',
    aside: 'an aside',
    b: 'some words',
    blockquote: 'a quotation',
    button: 'a button',
    code: 'some code',
    dd: 'a definition',
    div: 'a block',
    dt: 'a term',
    em: 'some words',
    figcaption: 'a caption',
    figure: 'a figure',
    footer: 'a footer',
    h1: 'a heading',
    h2: 'a heading',
    h3: 'a heading',
    h4: 'a heading',
    h5: 'a heading',
    h6: 'a heading',
    header: 'a header',
    img: 'an image',
    li: 'a list item',
    nav: 'a navigation',
    ol: 'a list',
    p: 'a paragraph',
    pre: 'some code',
    section: 'a section',
    span: 'some words',
    strong: 'some words',
    svg: 'a drawing',
    table: 'a table',
    td: 'a cell',
    th: 'a column head',
    tr: 'a row',
    ul: 'a list',
}

/**
 * Take a change the reader made on the page, as the bridge reports it, at a time in milliseconds. Typing on in one
 * element, or dragging through a color picker, adds to the step already begun, until a pause, another change, or
 * `settle`. With `more`, the next change reported is of the same act, as when moving one element restates the move of
 * another: they are held until the last, which `more` is not said of, and are then one step. A tray that is full takes
 * no new change, nor any of the act that made it, and has the bridge put each back. A change stays on the element it
 * was first told of, whatever is reported under its id later.
 */
export function record(tray: Tray, id: string, op: Op | null, at: number, more = false): Done {
    const reported = [...tray.held, { id, op }]
    // As many as the changes a tray holds, and the new one: a page that never ends its act cannot fill the memory.
    if (more && reported.length <= MAX_OPS) {
        return { tray: { ...tray, held: reported }, send: [], said: '' }
    }
    const whole = tray.held.length > 0 ? { ...tray, held: [] } : tray
    // The last said of each change is what it is.
    const moves = [...new Map(reported.map((one) => [one.id, one.op]))]
        .map(([on, to]): Move => ({ id: on, from: opIn(whole, on), to: aimed(whole, on, to) }))
        .filter(({ from, to }) => !same(from, to))
    const [only, ...others] = moves
    if (only === undefined) {
        return { tray: whole, send: [], said: '' }
    }
    const made = moves.filter(({ from }) => from === null).length - moves.filter(({ to }) => to === null).length
    if (made > 0 && whole.changes.length + made > MAX_OPS) {
        const back = moves.map(({ id: on, from }) => ({ id: on, from, to: from })).toReversed()
        return { tray: settle(whole), send: sends(back, tray), said: FULL }
    }
    const named = { ...whole, older: olderWith(whole, moves) }
    return others.length > 0 ? { ...act(named, moves), send: [] } : stream(named, only, at)
}

/** End the step being typed, so that the next key begins another: the reader left the element, or acted elsewhere. */
export function settle(tray: Tray): Tray {
    return tray.typing === null ? tray : { ...tray, typing: null }
}

/** Take back the newest step. */
export function undo(tray: Tray): Done {
    const step = tray.past.at(-1)
    if (step === undefined) {
        return { tray, send: [], said: '' }
    }
    // Backwards, so that what was put back last is changed again first.
    const back = step.map(({ id, from, to }) => ({ id, from: to, to: from })).toReversed()
    return {
        tray: moved(tray, back, tray.past.slice(0, -1), [...tray.future, step]),
        send: sends(back, tray),
        said: `Undid: ${told(step)}.`,
    }
}

/** Do again the step last undone. */
export function redo(tray: Tray): Done {
    const step = tray.future.at(-1)
    if (step === undefined) {
        return { tray, send: [], said: '' }
    }
    return {
        tray: moved(tray, step, [...tray.past, step], tray.future.slice(0, -1)),
        send: sends(step, tray),
        said: `Did again: ${told(step)}.`,
    }
}

/** Put one change back as published, wherever it is in the tray: a step of its own, which undo takes back. */
export function putBack(tray: Tray, id: string): Done {
    const from = opIn(tray, id)
    return from === null ? { tray, send: [], said: '' } : act(tray, [{ id, from, to: null }])
}

/** Put every change back as published: one step, which undo takes back whole. */
export function discard(tray: Tray): Done {
    // The newest first, as undoing them one by one would.
    const moves = tray.changes.map(({ id, op }) => ({ id, from: op, to: null })).toReversed()
    return moves.length === 0 ? { tray, send: [], said: '' } : act(tray, moves)
}

/** Note that the bridge could not find a change's element on the page: it stays in the tray, and says so there. */
export function missed(tray: Tray, id: string): Tray {
    return opIn(tray, id) === null || tray.missed.includes(id) ? tray : { ...tray, missed: [...tray.missed, id] }
}

/** Note that what a change is on is on the page again: its scripts had taken it away. */
export function found(tray: Tray, id: string): Tray {
    return tray.missed.includes(id) ? { ...tray, missed: tray.missed.filter((one) => one !== id) } : tray
}

/** What to send the bridge to show every change on a page as published: after a reload, or on another version. */
export function replay(tray: Tray): EditSet[] {
    return sends(
        tray.changes.map(({ id, op }) => ({ id, from: null, to: op })),
        tray,
    )
}

/**
 * Take the changes made on one version to a later one, after any already made there. What undo held was the earlier
 * version's page, so it is not taken. One the later version's tray changes in the same way itself, or has no room for,
 * stays where it is: an element has one change of a kind, and the newer is what the reader last said of it.
 */
export function carry(tray: Tray, onto: Tray = EMPTY): Carried {
    const free = tray.changes.filter((one) => !onto.changes.some((other) => alike(one, other)))
    const taken = free.slice(0, MAX_OPS - onto.changes.length)
    const left = tray.changes.filter((one) => !taken.includes(one))
    return {
        to: trayWith([...onto.changes, ...taken], [...onto.older, ...taken.map(({ op }) => op)]),
        from: trayWith(left, tray.older),
        taken: taken.length,
        clashed: tray.changes.length - free.length,
    }
}

/** What is left once these changes were sent: those made, or made again, since, and nothing sent for undo to undo. */
export function sent(tray: Tray, changes: readonly Change[]): Tray {
    return { ...trayWith(unsentOf(tray.changes, changes), tray.older), held: tray.held }
}

/** Those of some changes that are not among those sent: by what they are, since a reload makes each anew. */
export function unsentOf(changes: readonly Change[], gone: readonly Change[]): Change[] {
    return changes.filter(({ op }) => !gone.some((one) => same(one.op, op)))
}

/** Those of the changes sent that the reader has put back since: neither as they were sent, nor made into others. */
export function putBackOf(went: readonly Change[], now: readonly Change[]): Change[] {
    return unsentOf(went, now).filter(({ id }) => !now.some((one) => one.id === id))
}

/** Whether what a change quotes of the page holds characters that draw nothing: the agent gets them, unshown. */
export function unseenIn(op: Op): boolean {
    const shown = [wordsOf(op.target)]
    if (op.op === 'text') {
        shown.push(op.quote.exact)
    } else if (op.op === 'reorder' && op.before) {
        shown.push(wordsOf(op.before))
    }
    return shown.some((words) => seen(words) !== words)
}

/** Whether what is to be sent is what was sent before with no answer: the same changes in the same order, and note. */
export function sameSend(a: Omit<Send, 'key'>, b: Omit<Send, 'key'>): boolean {
    return (
        a.version === b.version &&
        a.note === b.note &&
        a.changes.length === b.changes.length &&
        a.changes.every(({ op }, i) => same(op, b.changes[i]?.op ?? null))
    )
}

/** Whether a tray holds the very changes it was shown with, in their order: nothing came, went, or became another. */
export function unchanged(tray: Tray, shown: readonly Change[]): boolean {
    return tray.changes.length === shown.length && tray.changes.every(({ op }, i) => op === shown[i]?.op)
}

/** The restyling of an element in the tray, which the inspector's "Reset" puts back, or null. */
export function restyling(tray: Tray, target: Target): string | null {
    const on = tray.changes.find(
        ({ op }) =>
            op.op === 'style' &&
            // Which of its tag's it was, on an earlier version, says nothing here.
            (tray.older.includes(op)
                ? likewise(op.target, target)
                : op.target.tag === target.tag && op.target.index === target.index),
    )
    return on?.id ?? null
}

/** Say a change in words. */
export function lineOf(op: Op): Line {
    const label = `${verbOf(op)} ${nameOf(op.target)}`
    const words = wordsOf(op.target)
    switch (op.op) {
        case 'text': {
            const part = { name: '', was: op.quote.exact, now: op.after }
            const said = sentence(told([{ id: '', from: null, to: op }]))
            return { label, words: beside(op), parts: [part], said }
        }
        case 'style': {
            const parts = partsOf(null, op)
            return { label, words, parts, said: sentence(told([{ id: '', from: null, to: op }])) }
        }
        case 'hide': {
            const parts = words ? [{ name: '', was: words, now: '' }] : []
            return { label, words: '', parts, said: sentence(told([{ id: '', from: null, to: op }])) }
        }
        case 'reorder': {
            const parts = [{ name: placeOf(op.before), was: '', now: op.before ? wordsOf(op.before) : '' }]
            return { label, words, parts, said: sentence(told([{ id: '', from: null, to: op }])) }
        }
        default: {
            return op satisfies never
        }
    }
}

/** What the tray calls an element, by its tag: "a heading", or "an element" with the tag for one it has no name for. */
export function nameOf({ tag }: Pick<Target, 'tag'>): string {
    return Object.hasOwn(NAMES, tag) ? (NAMES[tag] ?? '') : `an element (${tag})`
}

/** The words that say which element a target is: its opening ones, or its label; empty with neither. */
export function wordsOf({ quote, label }: Pick<Target, 'quote' | 'label'>): string {
    return quote?.exact ?? label ?? ''
}

/** Where a tray is kept in session storage: one per version, whose elements its ops name. */
export function keyOf(artifactId: string, version: number): string {
    return `louvre:edits:${artifactId}:${String(version)}`
}

/** Keep a tray's changes and note through a reload of the tab, though not its undo. Storage refused is no error. */
export function save(storage: Pick<Storage, 'setItem' | 'removeItem'>, key: string, tray: Tray, note: string): void {
    try {
        if (tray.changes.length === 0 && !note) {
            storage.removeItem(key)
        } else {
            storage.setItem(key, JSON.stringify({ changes: tray.changes.map((one) => laterOf(one, tray)), note }))
        }
    } catch {
        // The tray is still in the page: only a reload would lose it.
    }
}

/** Where a send not yet answered is kept: one per artifact, as one is settled before another is made. */
export function sendKeyOf(artifactId: string): string {
    return `louvre:send:${artifactId}`
}

/** Keep a send through a reload of the tab until it is answered, or, null, no longer. Storage refused is no error. */
export function saveSend(storage: Pick<Storage, 'setItem' | 'removeItem'>, key: string, send: Send | null): void {
    try {
        if (send) {
            storage.setItem(key, JSON.stringify(send))
        } else {
            storage.removeItem(key)
        }
    } catch {
        // It is still in the page: only a reload would lose it, and the tray with it.
    }
}

/** Read back a send `saveSend` kept, or null for none, or for what is not one whole. */
export function restoreSend(storage: Pick<Storage, 'getItem'>, at: string): Send | null {
    const read = parsed(storage, at)
    const { key, version, note, changes } = (typeof read === 'object' && read !== null ? read : {}) as Record<
        string,
        unknown
    >
    const kept = changesIn(changes)
    const whole = Array.isArray(changes) && kept.length > 0 && kept.length === changes.length
    if (typeof key !== 'string' || !SEND_KEY.test(key) || typeof version !== 'number' || !whole) {
        return null
    }
    return { key, version, note: typeof note === 'string' ? note : '', changes: kept.map(({ id, op }) => ({ id, op })) }
}

/** Read back a tray `save` kept, with what to send the bridge to show it. What is not a change is left out. */
export function restore(storage: Pick<Storage, 'getItem'>, key: string): Kept {
    const stored = parsed(storage, key)
    const kept = typeof stored === 'object' && stored !== null ? (stored as Record<string, unknown>) : {}
    const read = changesIn(kept['changes'])
    const changes = read.map(({ id, op }): Change => ({ id, op }))
    const older = read.filter(({ later }) => later).map(({ op }) => op)
    const tray = { ...EMPTY, changes, order: changes.map(({ id }) => id), older }
    return {
        tray,
        send: replay(tray),
        said: changes.length > 0 ? `${count(changes.length, 'change')} not yet sent.` : '',
        note: typeof kept['note'] === 'string' ? kept['note'].slice(0, MAX_NOTE) : '',
    }
}

/** The changes in what storage gave back, each marked if made on an earlier version: what is not one is left out. */
function changesIn(stored: unknown): (Change & { later: boolean })[] {
    const changes: (Change & { later: boolean })[] = []
    for (const one of Array.isArray(stored) ? (stored as unknown[]) : []) {
        const { id, op, later } = (typeof one === 'object' && one !== null ? one : {}) as Record<string, unknown>
        const change = opOf(op)
        const named = typeof id === 'string' && id !== '' && id.length <= MAX_ID
        if (named && change && changes.length < MAX_OPS && !changes.some((known) => known.id === id)) {
            changes.push({ id, op: change, later: later === true })
        }
    }
    return changes
}

/** A tray of these changes, with nothing to undo. */
function trayWith(changes: readonly Change[], older: readonly Op[]): Tray {
    return { ...EMPTY, changes, order: changes.map(({ id }) => id), older }
}

/** Whether two changes, on two versions of a page, are of one kind to one element, named by its words. */
function alike(a: Change, b: Change): boolean {
    return a.id === b.id || (a.op.op === b.op.op && likewise(a.op.target, b.op.target))
}

/** Whether two versions' names are of one element, by its words, or its label, id, or place where it has none. */
function likewise(one: Target, other: Target): boolean {
    if (one.tag !== other.tag) {
        return false
    }
    const named = one.quote?.exact ?? one.label
    if (named !== null) {
        return named === (other.quote?.exact ?? other.label)
    }
    return one.id === '' ? one.index === other.index && other.quote === null : one.id === other.id
}

function opIn(tray: Tray, id: string): Op | null {
    return tray.changes.find((change) => change.id === id)?.op ?? null
}

/** A change as reported, but on the element its id was first told of, as far back as undo goes. */
function aimed(tray: Tray, id: string, op: Op | null): Op | null {
    const step = [...tray.past, ...tray.future].flat().find((move) => move.id === id)
    const first = opIn(tray, id) ?? step?.from ?? step?.to
    return op && first ? { ...op, target: first.target } : op
}

/** The ops made on an earlier version, and what these moves make of any, which still name their elements as there. */
function olderWith(tray: Tray, moves: readonly Move[]): readonly Op[] {
    const again = moves.flatMap(({ to }) => (to && tray.older.some(({ target }) => target === to.target) ? [to] : []))
    if (again.length === 0) {
        return tray.older
    }
    // Only what undo or redo may bring back is kept, so typing on does not fill the memory.
    const live = new Set([
        ...tray.changes.map(({ op }) => op),
        ...tray.past.flat().flatMap(({ from, to }) => [from, to]),
    ])
    return [...tray.older.filter((op) => live.has(op)), ...again]
}

/** Record one change made by itself, which may go on with the step already begun. */
function stream(tray: Tray, { id, from, to }: Move, at: number): Done {
    const [open] = tray.past.at(-1) ?? []
    const goesOn =
        open?.id === id &&
        tray.typing !== null &&
        at - tray.typing < TYPING_PAUSE &&
        (same(open.from, to) || streams(open.from, to))
    const now: Move = { id, from: goesOn ? open.from : from, to }
    const before = goesOn ? tray.past.slice(0, -1) : tray.past
    // Back to where the step began: it leaves nothing to undo.
    const nothing = same(now.from, to)
    const past = nothing ? before : [...before, [now]].slice(-MOST_STEPS)
    const flows = goesOn || streams(now.from, to)
    return {
        tray: { ...moved(tray, [now], past, []), typing: !nothing && flows ? at : null },
        send: [],
        said: sentence(flows && to ? begun(from, to) : told([now])),
    }
}

// Both read through `opOf`, which writes an op's fields in one order, but for its styles: those are in the order they
// were set. What a property was is not asked, since it is the page's and no change of the reader's.
function same(a: Op | null, b: Op | null): boolean {
    if (a?.op === 'style' && b?.op === 'style') {
        return JSON.stringify(a.target) === JSON.stringify(b.target) && differing(a.set, b.set).length === 0
    }
    return a === b || JSON.stringify(a) === JSON.stringify(b)
}

/** Whether a step from one state to another may go on: words being typed, or one color being picked. */
function streams(from: Op | null, to: Op | null): boolean {
    const kind = (to ?? from)?.op
    if (kind === 'style') {
        const [property, ...more] = differing(setBy(from), setBy(to))
        return property !== undefined && more.length === 0 && COLORS.includes(property)
    }
    return kind === 'text'
}

function setBy(op: Op | null): Styles {
    return op?.op === 'style' ? op.set : {}
}

/** Do a step that is not typing, ending any that is. */
function act(tray: Tray, moves: readonly Move[]): Done {
    return {
        tray: moved(tray, moves, [...tray.past, moves].slice(-MOST_STEPS), []),
        send: sends(moves, tray),
        said: sentence(told(moves)),
    }
}

function sends(moves: readonly Move[], tray: Tray): EditSet[] {
    return moves.map(({ id, to }) => ({ type: 'edit-set', ...laterOf({ id, op: to }, tray) }))
}

/** A change, marked when it was made on an earlier version of the page. */
function laterOf<T extends { op: Op | null }>(change: T, { older }: Tray): T & { later?: true } {
    return change.op && older.includes(change.op) ? { ...change, later: true } : change
}

/** The tray with its changes moved and its undo and redo as given: the one place a tray is made from another. */
function moved(tray: Tray, moves: readonly Move[], past: Tray['past'], future: Tray['future']): Tray {
    const ops = new Map(tray.changes.map(({ id, op }) => [id, op]))
    for (const { id, to } of moves) {
        if (to === null) {
            ops.delete(id)
        } else {
            ops.set(id, to)
        }
    }
    const live = new Set([...ops.keys(), ...[...past, ...future].flat().map(({ id }) => id)])
    const order = [...new Set([...tray.order, ...moves.map(({ id }) => id)])].filter((id) => live.has(id))
    const changes = order.flatMap((id) => {
        const op = ops.get(id)
        return op ? [{ id, op }] : []
    })
    const lost = tray.missed.filter((id) => !moves.some((move) => move.id === id))
    return { ...tray, changes, past, future, order, typing: null, missed: lost }
}

function verbOf(op: Op): string {
    switch (op.op) {
        case 'text': {
            return op.after ? 'Rewrote' : 'Removed words from'
        }
        case 'style': {
            return 'Restyled'
        }
        case 'hide': {
            return 'Hid'
        }
        case 'reorder': {
            return 'Moved'
        }
        default: {
            return op satisfies never
        }
    }
}

/** What of an element a change was to, to follow "put back": nothing for a hidden one, which is back whole. */
function ofOne(op: Op): string {
    switch (op.op) {
        case 'text': {
            return 'the words of '
        }
        case 'style': {
            return 'the style of '
        }
        case 'hide': {
            return ''
        }
        case 'reorder': {
            return 'the place of '
        }
        default: {
            return op satisfies never
        }
    }
}

function placeOf(before: Target | null): string {
    return before ? `Before ${nameOf(before)}` : 'To the end'
}

/** What a restyling changed since another of the same element, or since the page as published. */
function partsOf(from: StyleOp | null, to: StyleOp): Part[] {
    const was = { ...to.was, ...from?.was, ...from?.set }
    const now = { ...from?.was, ...to.was, ...to.set }
    const changed = differing(from?.set ?? {}, to.set)
    return changed.map((property) => ({
        name: propertyWord(property),
        was: valueWord(property, was[property] ?? ''),
        now: valueWord(property, now[property] ?? ''),
    }))
}

/**
 * Say what is being typed in, or which color is being dragged through, but not to what: a sentence said again at each
 * key would talk over the reader, and one that has not changed is not said again.
 */
function begun(from: Op | null, to: Op): string {
    const did = `${verbOf(to)} ${nameOf(to.target)}`
    const changing = differing(setBy(from), setBy(to)).map((property) => propertyWord(property).toLowerCase())
    return changing.length > 0 ? `${quoted(did, wordsOf(to.target))}: ${changing.join(', ')}` : did
}

/** An element's opening words, for a change of words in it, or empty when the words replaced are those already. */
function beside(op: TextOp): string {
    const words = wordsOf(op.target)
    return op.quote.exact.startsWith(words) ? '' : words
}

/** Say a step, to follow "Undid:", or as a sentence of its own. */
function told(moves: readonly Move[]): string {
    if (moves.length > 1 && moves.every(({ to }) => to === null)) {
        return `put back ${count(moves.length, 'change')}`
    }
    // Of an act that restated other changes, what the reader did: the bridge reports it last.
    const { from, to } = moves.at(-1) ?? { from: null, to: null }
    if (to === null) {
        // Which change of the element's, as it may have several: said the same twice, the second is not heard.
        return from ? `put back ${quoted(`${ofOne(from)}${nameOf(from.target)}`, wordsOf(from.target))}` : ''
    }
    const did = `${verbOf(to).toLowerCase()} ${nameOf(to.target)}`
    const words = wordsOf(to.target)
    switch (to.op) {
        case 'text': {
            const { quote, after } = to
            const where = quoted(did, beside(to))
            return after
                ? `${where}: ${passage(quote.exact)} to ${passage(after)}`
                : `${where}: ${passage(quote.exact)}`
        }
        case 'style': {
            const parts = partsOf(from?.op === 'style' ? from : null, to)
            const changed = parts.map(({ name, was, now }) =>
                [name.toLowerCase(), was, 'to', now].filter(Boolean).join(' '),
            )
            return `${quoted(did, words)}: ${changed.join(', ')}`
        }
        case 'hide': {
            return quoted(did, words)
        }
        case 'reorder': {
            const at = placeOf(to.before)
            const place = quoted(at.charAt(0).toLowerCase() + at.slice(1), to.before ? wordsOf(to.before) : '')
            return `${quoted(did, words)} ${place}`
        }
        default: {
            return to satisfies never
        }
    }
}

function quoted(what: string, words: string): string {
    return words ? `${what}, ${passage(words)}` : what
}

function passage(words: string): string {
    return `“${words.length > SAID ? `${words.slice(0, SAID).trimEnd()}…` : words}”`
}

function sentence(words: string): string {
    return words ? `${words.charAt(0).toUpperCase()}${words.slice(1)}.` : ''
}

function parsed(storage: Pick<Storage, 'getItem'>, key: string): unknown {
    try {
        return JSON.parse(storage.getItem(key) ?? 'null')
    } catch {
        return null
    }
}
