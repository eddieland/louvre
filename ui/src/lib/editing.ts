// Edit mode on an artifact's page (REQUIREMENTS U22, ui/DESIGN.md "Editing"): the reader's changes, made in the frame
// or from the margin, kept in a tray for the version they are on, and sent to the page's agent. What the frame says of
// them is the page's to say (D008): it is taken only while the reader has edit mode on, and goes nowhere but the tray.

import { useEffect, useEffectEvent, useRef, useState, useSyncExternalStore } from 'react'
import type { RefObject } from 'react'

import type { Action, EditColors, Picked } from '@/bridge/edits'
import { CHANNEL } from '@/bridge/protocol'
import type { FromBridge, ToBridge } from '@/bridge/protocol'
import type { EditInspectorProps } from '@/components/edit-inspector'
import type { EditTrayProps, Sending } from '@/components/edit-tray'
import { ApiError, useSendEdits } from '@/lib/api'
import type { Present, Thread } from '@/lib/api'
import {
    carry,
    discard,
    found,
    MAX_NOTE,
    missed,
    putBack,
    putBackOf,
    record,
    redo,
    replay,
    restyling,
    sameSend,
    sent as sentFrom,
    settle,
    unchanged,
    undo,
    unsentOf,
} from '@/lib/edits'
import type { Carried, Change, Done, EditSet, Send, Tray } from '@/lib/edits'
import { count } from '@/lib/format'
import { heldBy } from '@/lib/held'
import type { Held } from '@/lib/held'
import type { Theme } from '@/lib/theme'
import { traysIn } from '@/lib/trays'
import type { Trays, Unsent } from '@/lib/trays'

/** How long Send waits for the frame's last word on what was being typed, in milliseconds: it answers in a few. */
const LAST_WORD = 300
/** How near the window's edge, or the sheet's, a selected element may be, in pixels. */
const EDGE = 16

/** What the server refuses before it looks at what was sent, so it says nothing of whether that arrived before. */
const UNREAD: ReadonlySet<number> = new Set([401, 403, 408, 429])
/** What the tray says of a send whose answer it never had. */
const LOST = 'Louvre did not answer.'
/** Where sending stands with nothing sent, and with a send from before the page was opened never answered. */
const IDLE: Sending = { state: 'idle' }
const DOUBTED: Sending = { state: 'failed', why: LOST, unsure: true }

/** What the frame says that edit mode takes: what the reader did in it, and that it is ready to be told of edits. */
export type OfEdits = Extract<
    FromBridge,
    { type: 'ready' | 'edit-op' | 'edit-selected' | 'edit-missed' | 'edit-found' | 'edit-key' }
>

/** What edit mode needs of the artifact's page. */
export interface EditingGiven {
    /** The artifact. */
    artifactId: string
    /** Its trays, from `useTrays`. */
    trays: Trays
    /** The version shown. */
    version: number
    /** Whether this page may be edited: a signed-in reader's, on a page that is not a map, and not being compared. */
    editable: boolean
    /** Whether the page shows the changes: not while it is compared, when it is its version as published. */
    drawn: boolean
    /** The artifact's frame. */
    frameRef: RefObject<HTMLIFrameElement | null>
    /** The margin, or the sheet, which holds the tray. */
    railRef: RefObject<HTMLElement | null>
    /** The button that turns edit mode on and off. */
    toggleRef: RefObject<HTMLButtonElement | null>
    /** Whether the margin is a sheet over the page. */
    narrow: boolean
    /** The theme the outlines are drawn in. */
    theme: Theme
}

/** What the margin shows of edit mode. */
export type PanelProps = EditInspectorProps & Omit<EditTrayProps, 'waiting'>

/** Edit mode, and the reader's changes to the version shown. */
export interface Editing {
    /** Whether edit mode is on. */
    on: boolean
    /** Whether nothing is selected, while it is on: the frame itself then shows where the keyboard is. */
    bare: boolean
    /** How many changes wait unsent. */
    unsent: number
    /** Whether changes are on their way: whether they are unsent is not known until they have arrived, or not. */
    sending: boolean
    /** The thread that carries the changes last sent on this visit, or null. */
    sent: Sent | null
    /** Whether the page shows changes of the reader's that its version does not have, sent or not. */
    changed: boolean
    /** Turn it on, the focus going to the page, or off, the focus going back to the button that turns it on. */
    toggle: () => void
    /** Turn it off, the focus going wherever the reader is being taken. */
    leave: () => void
    /** Take what the frame said of edits, or that it is ready. */
    hear: (message: OfEdits) => void
    /** Take a key pressed in Louvre's page; whether edit mode has it, so nothing else does. */
    key: (event: KeyboardEvent) => boolean
    /** Take the unsent changes on one version to a later one, which the page shows, or is then to show. */
    take: (from: number, to: number) => Carried
    /** Go to the changes in the margin, or in the sheet, where what is selected may be above them. */
    toTray: () => void
    /** What the margin shows of it. */
    panel: PanelProps
}

/** The changes last sent. */
export interface Sent {
    /** The version they were made on. */
    version: number
    /** The thread that carries them. */
    threadId: string
    /** How many they were. */
    changes: number
    /** Every change sent on that version, as last sent: still on its page, until the agent's version replaces it. */
    applied: readonly Change[]
}

/** A reader's trays of an artifact, one for each version, kept while the tab is open and through a reload. */
export function useTrays(artifactId: string, readerId: string): Trays {
    const [trays] = useState(() => traysIn(`${readerId}/${artifactId}`))
    return trays
}

/**
 * The version to show: the one chosen, else the latest, but for a reader with changes not sent on the version they
 * have open, whom a newer one does not move until the page has asked for theirs by its number.
 */
export function useStaying(trays: Trays, latest: number, chosen: number | undefined): number {
    const [known, setKnown] = useState(latest)
    const unsent = useUnsent(trays, known).tray.changes.length > 0
    if (known !== latest && (chosen !== undefined || !unsent)) {
        setKnown(latest)
    }
    return Math.min(chosen ?? (unsent ? known : latest), latest)
}

/** What is unsent on a version, kept current. */
export function useUnsent(trays: Trays, version: number): Unsent {
    return useSyncExternalStore(trays.subscribe, () => trays.get(version))
}

/** The version before the latest that has changes not sent: the one shown, else the newest such, or null for none. */
export function useStranded(trays: Trays, version: number, latest: number): number | null {
    return useSyncExternalStore(trays.subscribe, () => {
        const has = (n: number) => n < latest && trays.get(n).tray.changes.length > 0
        for (let n = latest - 1; n > 0 && !has(version); n -= 1) {
            if (has(n)) {
                return n
            }
        }
        return has(version) ? version : null
    })
}

/** Edit mode on the version shown: what the frame says of edits goes to its tray, and what the tray does, to it. */
export function useEditing(given: EditingGiven): Editing {
    const { artifactId, trays, version, editable, drawn, frameRef, railRef, toggleRef, narrow, theme } = given
    const { tray, note } = useUnsent(trays, version)
    // The version edit mode was turned on for: another version is another page, which the reader turns it on for.
    const [at, setAt] = useState<number | null>(null)
    const on = editable && at === version
    if (at !== null && at <= version && !on) {
        setAt(null)
    }
    const [picked, setPicked] = useState<Picked | null>(null)
    const [said, setSaid] = useState('')
    // Where the last send of this visit stands, by the version it was made on.
    const [sending, setSending] = useState<{ version: number; now: Sending } | null>(null)
    const pending = useSyncExternalStore(trays.subscribe, trays.pending)
    const [sent, setSent] = useState<Sent | null>(null)
    const [reveals, setReveals] = useState(0)
    // The changes sent that the reader has since put back on the page: the agent has them all the same.
    const [withdrawn, setWithdrawn] = useState<ReadonlySet<string>>(new Set())
    const post = useSendEdits(artifactId)
    // What Send waits for: the frame saying nothing is selected, which it says after its last word on what was typed.
    const quiet = useRef<(() => void) | null>(null)
    // The version whose page has said it is there: the focus given to a frame still loading goes to nothing in it.
    const ready = useRef<number | null>(null)
    // Whether a change moved what is selected, so that it is brought into view where it is now.
    const moving = useRef(false)

    const tell = (message: ToBridge) => frameRef.current?.contentWindow?.postMessage(message, '*')
    const mode = (now: boolean) => tell({ channel: CHANNEL, type: 'edit', on: now, colors: colorsOf() })
    const applied = sent?.version === version ? sent.applied : []
    const forward = (sets: readonly EditSet[]) => {
        for (const one of sets) {
            // What was sent stays on the page: a change made to it since is put back to that, not as published.
            const op = one.op ?? applied.find(({ id }) => id === one.id)?.op ?? null
            tell({ channel: CHANNEL, ...one, op })
        }
        withdraw(sets.map(({ id }) => ({ id, back: false })))
    }
    const withdraw = (each: readonly { id: string; back: boolean }[]) => {
        const back = each.filter((one) => one.back && applied.some(({ id }) => id === one.id)).map(({ id }) => id)
        const rest = new Set(each.map(({ id }) => id))
        setWithdrawn((now) => new Set([...[...now].filter((id) => !rest.has(id)), ...back]))
    }
    const does = (done: Done) => {
        if (done.tray !== trays.get(version).tray) {
            trays.set(version, { tray: done.tray })
        }
        forward(done.send)
        if (done.said) {
            setSaid(done.said)
            // One on its way is not to be sent again before it is known to have arrived, whatever the page says.
            setSending((was) => (was?.now.state === 'sending' ? was : { version, now: { state: 'idle' } }))
        }
    }

    /** Put every change on the page, what was sent first. */
    const draw = () => {
        if (drawn) {
            forward(applied.map(({ id, op }) => ({ type: 'edit-set', id, op })))
            forward(replay(trays.get(version).tray))
        }
    }
    const redraw = useEffectEvent((shown: boolean) => {
        if (ready.current !== version) {
            return
        }
        if (shown) {
            draw()
            return
        }
        // As published, the last put on taken off first.
        const all = [...applied, ...trays.get(version).tray.changes]
        for (const id of new Set(all.map((change) => change.id).toReversed())) {
            tell({ channel: CHANNEL, type: 'edit-set', id, op: null })
        }
    })
    useEffect(() => redraw(drawn), [drawn])

    const hear = (message: OfEdits) => {
        const { tray: now } = trays.get(version)
        switch (message.type) {
            case 'ready': {
                ready.current = version
                setPicked(null)
                draw()
                if (on) {
                    mode(true)
                    // Turned on before the page was there to take the focus, which nothing else has had since.
                    if (document.activeElement === document.body || document.activeElement === toggleRef.current) {
                        frameRef.current?.focus({ preventScroll: true })
                    }
                }
                break
            }
            case 'edit-op': {
                // Only while the reader has edit mode on: at any other time it is the page's own scripts that say it.
                if (on) {
                    moving.current = true
                    does(recorded(now, message))
                    withdraw([{ id: message.id, back: message.op === null }])
                }
                break
            }
            case 'edit-selected': {
                const next = on ? message.picked : null
                if (!same(next, picked)) {
                    trays.set(version, { tray: settle(now) })
                }
                if (next && (moving.current || !same(next, picked))) {
                    setReveals(reveals + 1)
                }
                moving.current = false
                setPicked(next)
                if (!next) {
                    quiet.current?.()
                }
                break
            }
            case 'edit-missed': {
                trays.set(version, { tray: missed(now, message.id) })
                break
            }
            case 'edit-found': {
                trays.set(version, { tray: found(now, message.id) })
                break
            }
            case 'edit-key': {
                if (on) {
                    pressed(message.key)
                }
                break
            }
            default: {
                message satisfies never
            }
        }
    }

    const pressed = (key: 'undo' | 'redo' | 'escape') => {
        const { tray: now } = trays.get(version)
        if (key !== 'escape') {
            does(key === 'undo' ? undo(now) : redo(now))
        } else if (now.changes.length > 0) {
            // Out of the page to what was changed in it, on the way to sending it.
            toTray()
        } else {
            toggle()
        }
    }

    const toTray = () => railRef.current?.querySelector<HTMLElement>('.edit-tray')?.focus()

    const leave = () => {
        setPicked(null)
        setSaid('')
        setAt(null)
    }

    const toggle = () => {
        if (on) {
            leave()
            toggleRef.current?.focus()
        } else if (editable) {
            setPicked(null)
            setSaid('')
            setAt(version)
            if (ready.current === version) {
                frameRef.current?.focus({ preventScroll: true })
            }
        }
    }

    const key = (event: KeyboardEvent): boolean => {
        if (!on) {
            return false
        }
        const target = event.target instanceof Element ? event.target : null
        const field = target?.closest('textarea, input') ?? null
        const chord = event.metaKey || event.ctrlKey
        if (event.key === 'Escape') {
            if (target?.closest('.edit-inspector')) {
                // Back into the page, what is selected there kept, where the next one leaves it.
                frameRef.current?.focus({ preventScroll: true })
            } else if (field) {
                toTray()
            } else {
                toggle()
            }
        } else if (chord && !event.altKey && event.key.toLowerCase() === 'z' && !field) {
            event.preventDefault()
            pressed(event.shiftKey ? 'redo' : 'undo')
        } else if (event.key === 'e' && !chord && !event.altKey && !field && !target?.closest('button, a')) {
            toggle()
        }
        return true
    }

    const act = (action: Action) => {
        if (action.kind === 'text') {
            // The words are typed in the frame, so the keyboard goes there first.
            frameRef.current?.focus({ preventScroll: true })
        }
        tell({ channel: CHANNEL, type: 'edit-do', action })
    }

    /** End what is being typed, and wait for the frame's last word on it. */
    const settled = async () => {
        await new Promise<void>((resolve) => {
            quiet.current = resolve
            setTimeout(resolve, picked ? LAST_WORD : 0)
            mode(false)
            mode(true)
        })
        quiet.current = null
    }

    /**
     * Send what the tray showed as the reader pressed Send, and that alone. The page hears its frame's edit mode end,
     * and may answer with changes of its own: whatever comes meanwhile stops the send, for the reader to see first.
     */
    const send = async (changes: readonly Change[], words: string) => {
        setSending({ version, now: { state: 'sending' } })
        await settled()
        if (!unchanged(trays.get(version).tray, changes)) {
            // The page's own doing, or the reader's last words, told only now, which look the same from here.
            const why = 'your changes were still arriving. Look them over, then send them.'
            setSending({ version, now: { state: 'failed', why } })
            return
        }
        try {
            const now = { version, note: words.trim(), changes }
            const last = trays.pending()
            if (last && sameSend(last, now)) {
                await deliver(last, true)
            } else if (last && (await settledFirst(last))) {
                const rest = unsentOf(changes, last.changes)
                // The note went with what was settled, unless it was changed since.
                const left = last.note === now.note ? '' : now.note
                if (rest.length > 0) {
                    await deliver({ key: newKey(), version, note: left, changes: rest })
                }
            } else {
                await deliver({ key: newKey(), ...now })
            }
            setSaid('')
            setSending({ version, now: { state: 'sent', changes: changes.length } })
        } catch (error) {
            setSending({ version, now: { state: 'failed', why: whyOf(error), unsure: trays.pending() !== null } })
        }
    }

    /**
     * Send this to the agent, kept until it is answered so that it can be sent again under the same key; `again` if it
     * was sent before.
     */
    const deliver = async (one: Send, again = false): Promise<void> => {
        trays.hold(one)
        const answered = () => {
            // Another may have been made since from this artifact's page, left and opened again.
            if (trays.pending()?.key === one.key) {
                trays.hold(null)
            }
        }
        const { key: name, changes, ...patch } = one
        let threadId = ''
        try {
            threadId = await post.mutateAsync({ ...patch, ops: changes.map(({ op }) => op), key: name })
        } catch (error) {
            if (error instanceof ApiError && error.status < 500 && !(again && UNREAD.has(error.status))) {
                answered()
            }
            throw error
        }
        answered()
        arrived(threadId, one)
    }

    /**
     * Settle what was sent and never answered, before anything else is sent, by sending it again as it was. Returns
     * whether it is the agent's now: one that is refused never arrived, so its changes are still to send.
     */
    const settledFirst = async (last: Send): Promise<boolean> => {
        try {
            await deliver(last, true)
            return true
        } catch (error) {
            if (trays.pending() === null) {
                return false
            }
            throw error
        }
    }

    /** Take what arrived out of the tray it was sent from, and out of this one, if it was taken to this version. */
    const arrived = (threadId: string, { version: from, note: went, changes }: Send) => {
        const { changes: here } = trays.get(version).tray
        for (const each of new Set([from, version])) {
            const { tray: now, note: noted } = trays.get(each)
            trays.set(each, { tray: sentFrom(now, changes), ...(noted.trim() === went && { note: '' }) })
        }
        setSent((was) => {
            const before = was?.version === version ? was.applied : []
            const all = new Map([...before, ...changes].map((change) => [change.id, change]))
            return { version, threadId, changes: changes.length, applied: [...all.values()] }
        })
        // One put back since it was sent is the agent's all the same.
        const back = putBackOf(changes, here)
        const all = new Set(changes.map(({ id }) => id))
        setWithdrawn((now) => new Set([...[...now].filter((id) => !all.has(id)), ...back.map(({ id }) => id)]))
    }

    const take = (from: number, to: number): Carried => {
        const [old, there] = [trays.get(from), trays.get(to)]
        const notes = [there.note, old.note].filter(Boolean).join('\n')
        const both = carry(old.tray, there.tray)
        if (both.taken > 0) {
            trays.set(to, { tray: both.to, note: notes.slice(0, MAX_NOTE) })
            trays.set(from, { tray: both.from, note: '' })
            setSaid(`${count(both.taken, 'change')} taken to the new version.`)
            if (to === version && drawn) {
                forward(replay(both.to))
            }
        }
        setAt(to)
        return both
    }

    const tellMode = useEffectEvent(() => mode(on))
    useEffect(() => {
        tellMode()
        // oxlint-disable-next-line react/exhaustive-effect-dependencies -- a theme changes the tokens colorsOf reads
    }, [on, theme])

    // What is selected is never left under the sheet, nor out of the window when a key or a move took it there.
    const reveal = useEffectEvent(() => {
        const frame = frameRef.current
        if (!frame || !picked) {
            return
        }
        const top = frame.getBoundingClientRect().top
        const least = EDGE
        const most = innerHeight - (narrow ? (railRef.current?.offsetHeight ?? 0) : 0) - EDGE
        const by = nearest(top + picked.top, top + picked.bottom, least, most)
        if (by !== 0) {
            scrollBy({ top: by })
        }
    })
    // oxlint-disable-next-line react/exhaustive-effect-dependencies -- each says that what is in view may have changed
    useEffect(() => reveal(), [reveals, on, narrow, tray.changes.length])

    const restyled = picked ? restyling(tray, picked.target) : null
    const changesOn = (one: number) => trays.get(one).tray.changes
    return {
        on,
        bare: on && picked === null,
        unsent: tray.changes.length,
        sending: sending?.now.state === 'sending',
        sent,
        changed: tray.changes.length + applied.length > 0,
        toggle,
        leave,
        hear,
        key,
        take,
        toTray,
        panel: {
            picked: on ? picked : null,
            restyled: restyled !== null,
            tray,
            note,
            said,
            sending: sending?.version === version ? sending.now : pending?.version === version ? DOUBTED : IDLE,
            onAction: act,
            onReset: () => (restyled ? does(putBack(tray, restyled)) : undefined),
            onNote: (words) => trays.set(version, { note: words }),
            onPutBack: (id) => does(putBack(tray, id)),
            onUndo: () => does(undo(tray)),
            onRedo: () => does(redo(tray)),
            onDiscard: () => does(discard(tray)),
            onSend: () => void send(tray.changes, note),
            doubted: pending ? putBackOf(pending.changes, [...tray.changes, ...changesOn(pending.version)]).length : 0,
            withdrawn: applied.filter(({ id }) => withdrawn.has(id)).length,
        },
    }
}

/** Where the changes last sent stand, or null when none were on this visit. */
export function heldOf(sent: Sent | null, threads: readonly Thread[], present: readonly Present[]): Held | null {
    const thread = threads.find(({ id }) => id === sent?.threadId)
    return sent ? heldBy(thread, present) : null
}

function recorded(tray: Tray, { id, op, more }: Extract<OfEdits, { type: 'edit-op' }>): Done {
    return record(tray, id, op, Date.now(), more)
}

/** How far to scroll so that what spans `top` to `bottom` is between two edges: the least that shows most of it. */
function nearest(top: number, bottom: number, least: number, most: number): number {
    if (top < least && bottom < most) {
        return Math.max(top - least, bottom - most)
    }
    return bottom > most && top > least ? Math.min(bottom - most, top - least) : 0
}

function same(a: Picked | null, b: Picked | null): boolean {
    return a?.target.tag === b?.target.tag && a?.target.index === b?.target.index
}

function whyOf(error: unknown): string {
    if (error instanceof ApiError) {
        const said = error.message.charAt(0).toUpperCase() + error.message.slice(1)
        return said.endsWith('.') ? said : `${said}.`
    }
    return LOST
}

/** A key for one send, which no other has. A page not served over HTTPS has no `crypto.randomUUID`. */
export function newKey(): string {
    return [...crypto.getRandomValues(new Uint8Array(16))].map((byte) => byte.toString(16).padStart(2, '0')).join('')
}

/** The tokens the bridge draws its outlines in, read from the page. */
function colorsOf(): EditColors {
    const style = getComputedStyle(document.documentElement)
    const token = (name: string) => style.getPropertyValue(`--${name}`).trim()
    return { accent: token('accent'), ink: token('ink'), paper: token('paper') }
}
