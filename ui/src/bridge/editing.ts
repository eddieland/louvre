// Edit mode, inside the frame (REQUIREMENTS U22): while Louvre's page has it on, a click selects an element, and the
// reader edits its words in place, restyles, hides, or moves it, by pointer or by key, and sees each at once.
//
// Each change is one op (./edits), put on the page by ./changes and told to Louvre's page as the reader makes it, where
// it is a line in a tray and no more (D008). Outside edit mode the page's own links and controls work as its author
// made them; the changes stay on it until Louvre's page takes them back.

import { changesOn, LOADS, LOOK_EVERY, stylesNow } from './changes'
import type { Change, Styles } from './changes'
import { MAX_VALUE, STYLE_PROPERTIES } from './edits'
import type { Action, EditColors, EditKey, Op, OpKind, Picked, Target } from './edits'
import { CONTROLS } from './elements'
import { outlinesOn } from './outline'
import type { Outlines } from './outline'
import { CHANNEL } from './protocol'
import type { FromBridge, ToBridge } from './protocol'
import { pick, pickable, shown, siblings } from './targets'
import type { Anchor } from './text'
import { typeIn } from './typing'
import type { Point, Typing } from './typing'

/** How often at most a reader's typing is told to the page, once its first change is, in milliseconds. */
const TELL_EVERY = 100
/** The events of the page's that edit mode takes for itself. */
const EVENTS = [
    'pointerdown',
    'pointerup',
    'pointermove',
    'pointerleave',
    'mousedown',
    'mouseup',
    'click',
    'auxclick',
    'dblclick',
    'touchstart',
    'touchend',
    'keydown',
    'keypress',
    'keyup',
    'beforeinput',
    'input',
    'compositionend',
    'paste',
    'dragstart',
    'drop',
    'submit',
    'focus',
    'focusout',
    'selectionchange',
]
/** Those the browser is kept from acting on: a link followed, a control pressed, words typed into the page's own. */
const REFUSED = new Set(['mousedown', 'click', 'auxclick', 'beforeinput', 'paste', 'dragstart', 'drop', 'submit'])

/** The words being edited now. */
interface Session {
    id: string
    host: HTMLElement
    /** What the element is named, to find it by when the page's scripts draw it again. */
    target: Target
    typing: Typing
    /** The change to these words before this edit. */
    before: Change | null
    /** The op Louvre's page was last told, as JSON. */
    told: string
    timer: ReturnType<typeof setTimeout> | undefined
}

/** What edit mode needs of the bridge. */
export interface Bridge {
    /** The page's document. */
    doc: Document
    /** Tell Louvre's page something. */
    send: (message: FromBridge) => void
    /** Mark and measure the page again, since a change moved it. */
    moved: () => void
    /** Whether an event is the reader's own act, and not one the page's scripts made. */
    trusted?: (event: Event) => boolean
}

/** Edit mode, as the bridge runs it. */
export interface Editing {
    /** Do what Louvre's page asks. */
    hear: (message: Extract<ToBridge, { type: 'edit' | 'edit-set' | 'edit-do' }>) => void
    /** Hear that the page's nodes or words changed. */
    touched: () => void
    /** Put the changes back on what the page's scripts have drawn again. */
    settle: () => void
    /** Draw the outlines where the elements are now, and tell Louvre's page of what is selected if it changed. */
    draw: () => void
    /** Where a passage of the page as published is now, or null when it is not known, or when nothing is edited. */
    place: (anchor: Anchor) => Range | null
}

/** Make the page editable, once Louvre's page turns edit mode on. */
export function editingOf({ doc, send, moved, trusted = (event) => event.isTrusted }: Bridge): Editing {
    const changes = changesOn(doc, moved)
    let mode: {
        off: AbortController
        outlines: Outlines
        sheet: HTMLElement
        colors: EditColors
        /** Leave the page's body the tab stop it was, or was not. */
        tabbable: () => void
    } | null = null
    let selected: Element | null = null
    // What the selected element was last named.
    let aim: Target | null = null
    let hovered: Element | null = null
    let told = 'null'
    let session: Session | null = null
    // Whether the page ended the reader's typing, not the reader: no key may then act on the page as if they had.
    let held = false
    let tabbed = false
    let touch = false
    let frame = 0
    let look: ReturnType<typeof setTimeout> | undefined
    // What Louvre's page set before the page was whole, to look for again once it is.
    let early: Extract<ToBridge, { type: 'edit-set' }>[] = []

    const tell = (id: string, op: Op | null, more = false) =>
        send({ channel: CHANNEL, type: 'edit-op', id, op, ...(more && { more }) })

    /** Make a change the reader made stand, or none for null, and tell Louvre's page. */
    const make = (element: Element, kind: 'style' | 'hide', op: Op | null) => {
        const last = changes.on(element, kind)
        const id = last?.id ?? newId(kind)
        if (op) {
            changes.put(id, op, { element, run: null, before: null })
        } else {
            changes.drop(id)
        }
        if (op ?? last) {
            tell(id, op)
        }
    }

    /** Make a change exactly what Louvre's page says it is. */
    const set = (message: Extract<ToBridge, { type: 'edit-set' }>) => {
        const { id, op, later = false } = message
        early = early.filter((one) => one.id !== id)
        if (session?.id === id) {
            // The page has said what these words are now, so what was typed since is not told.
            const { host, timer, typing } = session
            session = null
            clearTimeout(timer)
            typing.stop()
            changes.drop(id)
            changes.close(host)
        }
        if (!op) {
            changes.drop(id)
        } else if (!changes.set(id, op, later)) {
            if (doc.readyState === 'complete') {
                send({ channel: CHANNEL, type: 'edit-missed', id })
            } else {
                early.push(message)
            }
        }
        soon()
    }

    // --- Editing words in place ---

    /** Tell Louvre's page what the words being edited are, unless it was told. */
    const flush = (now: Session) => {
        clearTimeout(now.timer)
        now.timer = undefined
        const op = changes.on(now.host, 'text')?.op ?? null
        const said = JSON.stringify(op)
        if (said !== now.told) {
            now.told = said
            tell(now.id, op)
        }
    }

    const typed = () => {
        if (session) {
            const now = session
            now.typing.moved()
            changes.read(now.id, now.host, now.target)
            if (now.told === JSON.stringify(now.before?.op ?? null)) {
                // The first change is told at once: from then on the page's reader has changes, which no version loses.
                flush(now)
            } else {
                now.timer ??= setTimeout(() => flush(now), TELL_EVERY)
            }
        }
    }

    /** Give the words being edited the focus when Louvre's page focuses the frame, which leaves it on nothing there. */
    const refocus = (now: Session) => {
        requestAnimationFrame(() => {
            if (session === now && doc.hasFocus() && doc.activeElement !== now.host) {
                now.typing.focus()
            }
        })
    }

    /** End the edit in place, keeping its words, or putting back what they were before it. */
    const finish = (kept: boolean) => {
        const now = session
        if (!now) {
            return
        }
        session = null
        now.typing.stop()
        if (kept) {
            changes.read(now.id, now.host, now.target)
        } else if (now.before) {
            changes.put(now.id, now.before.op, now.before)
        } else {
            changes.drop(now.id)
        }
        // Drawn again as the change says, so redoing it later draws the same.
        changes.close(now.host)
        flush(now)
    }

    const type = (from: Element, point: Point | null) => {
        const host = changes.host(from)
        if (!(host instanceof HTMLElement) || session?.host === host) {
            session?.typing.focus()
            return
        }
        select(host)
        const target = changes.name(host)
        changes.open(host)
        const before = changes.on(host, 'text')
        session = {
            id: before?.id ?? newId('text'),
            host,
            target,
            typing: typeIn(host, point, typed),
            before,
            told: JSON.stringify(before?.op ?? null),
            timer: undefined,
        }
        soon()
    }

    /** Put the changes back on what the page's scripts have drawn again, and go on with the edit in place there. */
    const settle = () => {
        const cut = session?.host.isConnected === false ? session : null
        if (cut) {
            session = null
            clearTimeout(cut.timer)
            cut.typing.stop()
            changes.read(cut.id, cut.host, cut.target)
            // One the page copied whole is no element being typed in.
            for (const copy of doc.querySelectorAll<HTMLElement>('[data-louvre-text]')) {
                delete copy.dataset['louvreText']
                copy.removeAttribute('contenteditable')
            }
        }
        let host = cut && !changes.on(cut.host, 'text') ? changes.again(cut.host, cut.target) : null
        const { gone, back, later } = changes.settle(session?.host ?? null, (from, to) => {
            selected = selected === from ? to : selected
            host = cut?.host === from ? to : host
        })
        for (const id of gone) {
            send({ channel: CHANNEL, type: 'edit-missed', id })
        }
        for (const id of back) {
            send({ channel: CHANNEL, type: 'edit-found', id })
        }
        if (cut && host instanceof HTMLElement && !gone.includes(cut.id)) {
            const { before, typing } = cut
            selected = selected === cut.host ? host : selected
            changes.open(host)
            session = {
                ...cut,
                host,
                typing: typeIn(host, typing.left(), typed),
                before: before && { ...before, element: host },
                timer: undefined,
            }
            typed()
        } else if (cut) {
            changes.close(cut.host)
            flush(cut)
            held = true
        }
        if (selected && aim && !selected.isConnected) {
            selected = changes.again(selected, aim)
        }
        if (later) {
            // The page may not change again by then.
            clearTimeout(look)
            look = setTimeout(settle, LOOK_EVERY)
        }
    }

    /** Do the same at once where the page has drawn again what is typed in or selected, since it is acted on now. */
    const settled = () => {
        if ((session?.host ?? selected)?.isConnected === false) {
            settle()
        }
    }

    // --- Selecting ---

    const select = (element: Element | null, reveal = false) => {
        if (session && session.host !== element) {
            finish(true)
        }
        selected = element
        // Named now, not at the next frame: the page may have drawn it again by then, and this is how it is found.
        aim = element && changes.name(element)
        if (reveal) {
            element?.scrollIntoView({ block: 'nearest', inline: 'nearest' })
        }
        soon()
    }

    /** The next element in the page's order, or the one before, that may be selected and is shown. */
    const beside = (from: Element | null, back: boolean): Element | null => {
        const all = [...doc.body.querySelectorAll('*')]
        const step = back ? -1 : 1
        const start = from ? all.indexOf(from) + step : back ? all.length - 1 : 0
        for (let i = start; i >= 0 && i < all.length; i += step) {
            const element = all[i]
            if (element && pickable(element) && shown(element)) {
                return element
            }
        }
        return null
    }

    const picked = (element: Element): Picked => {
        const target = changes.name(element)
        const box = element.getBoundingClientRect()
        const { scrollY } = globalThis
        const kin = siblings(element)
        const at = kin.indexOf(element)
        return {
            target,
            words: target.quote?.exact ?? target.label ?? '',
            top: box.top + scrollY,
            bottom: box.bottom + scrollY,
            left: box.left,
            right: box.right,
            styles: stylesNow(element),
            can: { text: changes.host(element) !== null, up: at > 0, down: at !== -1 && at < kin.length - 1 },
        }
    }

    const act = (action: Action) => {
        if (action.kind === 'select') {
            const to = action.to
            if (to === 'none') {
                select(null)
            } else if (to === 'next' || to === 'previous') {
                select(beside(selected, to === 'previous') ?? selected, true)
            } else if (selected) {
                const near =
                    to === 'parent'
                        ? selected.parentElement && pick(selected.parentElement)
                        : [...selected.children].find((child) => pickable(child) && shown(child))
                select(near ?? selected, true)
            }
            return
        }
        const element = selected
        if (!element) {
            return
        }
        switch (action.kind) {
            case 'text': {
                type(element, null)
                break
            }
            case 'style': {
                restyle(element, action.set)
                break
            }
            case 'hide': {
                finish(true)
                make(element, 'hide', { op: 'hide', target: changes.name(element) })
                select(beside(element, false) ?? beside(element, true))
                break
            }
            case 'reorder': {
                finish(true)
                move(element, action.by)
                break
            }
            default: {
                action satisfies never
            }
        }
    }

    const restyle = (element: Element, wanted: Styles) => {
        const target = changes.name(element)
        const last = changes.on(element, 'style')
        const now: Styles = last?.op.op === 'style' ? { ...last.op.set } : {}
        const computed = changes.styles(element)
        for (const property of STYLE_PROPERTIES) {
            const value = wanted[property]?.trim()
            if (value === '' || value === computed[property]) {
                // What it was, chosen again, is no change.
                delete now[property]
            } else if (value && value.length <= MAX_VALUE && !LOADS.test(value) && CSS.supports(property, value)) {
                now[property] = value
            }
        }
        const was: Styles = {}
        for (const property of STYLE_PROPERTIES) {
            const value = computed[property]
            if (now[property] !== undefined && value !== undefined) {
                was[property] = value
            }
        }
        const op: Op | null = Object.keys(now).length > 0 ? { op: 'style', target, set: now, was } : null
        if (JSON.stringify(op) !== JSON.stringify(last?.op ?? null)) {
            make(element, 'style', op)
        }
    }

    const move = (element: Element, by: -1 | 1) => {
        const kin = siblings(element)
        const at = kin.indexOf(element)
        if (at === -1 || at + by < 0 || at + by >= kin.length) {
            return
        }
        const before = kin[by === 1 ? at + 2 : at - 1] ?? null
        const acts = changes.move(element, before, () => newId('reorder'))
        for (const [i, { id, op }] of acts.entries()) {
            tell(id, op, i < acts.length - 1)
        }
        element.scrollIntoView({ block: 'nearest', inline: 'nearest' })
    }

    // --- What the reader does in the frame ---

    const key = (which: EditKey) => send({ channel: CHANNEL, type: 'edit-key', key: which })

    const pressed = (event: KeyboardEvent, inside: boolean) => {
        // oxlint-disable-next-line typescript/no-deprecated -- Safari ends a composition with a key told only by this
        if (event.isComposing || event.keyCode === 229) {
            return
        }
        const mod = event.metaKey || event.ctrlKey
        if (mod && !event.altKey && event.key.toLowerCase() === 'z') {
            const which = event.shiftKey ? 'redo' : 'undo'
            event.preventDefault()
            if (!session?.typing.step(which)) {
                finish(true)
                key(which)
            }
            return
        }
        if (held && !mod && event.key !== 'Tab') {
            held = event.key !== 'Escape' && event.key !== 'Enter'
            event.preventDefault()
            return
        }
        if (session && inside) {
            if (event.key === 'Enter') {
                event.preventDefault()
                if (!event.shiftKey) {
                    finish(true)
                }
            } else if (event.key === 'Escape') {
                event.preventDefault()
                finish(false)
            } else if (event.key === ' ' && session.host.closest('button, summary')) {
                // The browser would press it.
                event.preventDefault()
                session.typing.insert('\u{A0}')
            }
            return
        }
        const action = event.shiftKey || mod ? null : keyed(event.key, event.altKey)
        if (action) {
            event.preventDefault()
            if (action.kind === 'text' && selected) {
                type(selected, null)
            } else {
                act(action)
            }
        } else if (event.key === 'Escape') {
            event.preventDefault()
            if (selected) {
                select(null)
            } else {
                key('escape')
            }
        } else if (event.key !== 'Tab' && !mod && event.target instanceof Element && event.target.closest(CONTROLS)) {
            event.preventDefault()
        }
    }

    const handle = (event: Event) => {
        // Chrome says a composition's end is the page's, and all it does is read the words.
        if (!trusted(event) && event.type !== 'compositionend') {
            return
        }
        if (event.type === 'keydown') {
            tabbed = (event as KeyboardEvent).key === 'Tab'
            settled()
            if (session && doc.activeElement !== session.host) {
                session.typing.focus()
            }
        }
        const target = event.target instanceof Element ? event.target : null
        const now = session
        const inside =
            now !== null &&
            ((event.target instanceof Node && now.host.contains(event.target)) ||
                (event.type === 'keydown' && doc.activeElement === now.host))
        // Neither the rest of the bridge nor the page's own scripts hear of it, but for one of the page's that listens
        // on the window as it captures, which was there first.
        event.stopImmediatePropagation()
        if (event.type === 'click' || (!inside && REFUSED.has(event.type))) {
            event.preventDefault()
        }
        switch (event.type) {
            case 'pointerdown': {
                held = false
                touch = (event as PointerEvent).pointerType === 'touch'
                break
            }
            case 'pointermove': {
                if ((event as PointerEvent).pointerType === 'mouse') {
                    hovered = target && !inside ? pick(target) : null
                    soon()
                }
                break
            }
            case 'pointerleave': {
                if (event.target === doc) {
                    hovered = null
                    soon()
                }
                break
            }
            case 'mousedown': {
                globalThis.focus()
                break
            }
            case 'click':
            case 'dblclick': {
                if (inside) {
                    break
                }
                const { clientX: x, clientY: y, detail } = event as MouseEvent
                // Drawn again between the press and its end, an element hears no click: what holds it does.
                const at = detail > 0 ? (doc.elementFromPoint(x, y) ?? target) : target
                // Selecting may scroll the page, so a double click is on what its first press selected.
                const twice = event.type === 'dblclick' || (detail === 2 && !touch)
                const on = (twice ? selected : null) ?? (at && pick(at))
                // A phone has no double click to give: a second tap on what is selected edits its words.
                if (on && (twice || (touch && on === selected)) && changes.host(on)) {
                    type(on, { x, y })
                } else {
                    select(on)
                }
                break
            }
            case 'keydown': {
                pressed(event as KeyboardEvent, inside)
                break
            }
            case 'beforeinput': {
                if (now && inside && !now.typing.before(event as InputEvent)) {
                    finish(true)
                }
                break
            }
            case 'input': {
                if (inside && !(event as InputEvent).isComposing) {
                    typed()
                }
                break
            }
            case 'selectionchange': {
                now?.typing.moved()
                break
            }
            case 'compositionend': {
                if (inside) {
                    typed()
                }
                break
            }
            case 'paste': {
                if (now && inside) {
                    event.preventDefault()
                    now.typing.insert((event as ClipboardEvent).clipboardData?.getData('text/plain') ?? '')
                }
                break
            }
            case 'dragstart':
            case 'drop': {
                event.preventDefault()
                break
            }
            case 'focus': {
                if (now && event.target === globalThis.window) {
                    refocus(now)
                }
                break
            }
            case 'focusout': {
                if (now && inside) {
                    flush(now)
                    // The focus left the words for another of the page's, or left the frame, where it may come back.
                    const { relatedTarget: to } = event as FocusEvent
                    if (to instanceof Node && !now.host.contains(to)) {
                        finish(true)
                        held = !tabbed
                    } else {
                        refocus(now)
                    }
                }
                break
            }
            default:
        }
    }

    // --- On, off, and drawing ---

    const turn = (on: boolean, colors: EditColors) => {
        if (mode) {
            mode.colors = colors
            if (!on) {
                held = false
                select(null)
                hovered = null
                draw()
                mode.off.abort()
                mode.outlines.remove()
                mode.sheet.remove()
                mode.tabbable()
                delete doc.documentElement.dataset['louvreEdit']
                mode = null
            }
        } else if (on) {
            const off = new AbortController()
            const sheet = doc.createElement('style')
            sheet.dataset['louvre'] = ''
            sheet.textContent =
                'html[data-louvre-edit] body *{cursor:default!important;user-select:none!important;' +
                '-webkit-user-select:none!important}html[data-louvre-edit] [data-louvre-text],' +
                'html[data-louvre-edit] [data-louvre-text] *{cursor:text!important;outline:none!important;' +
                'user-select:text!important;-webkit-user-select:text!important}' +
                // Louvre's page says where the keyboard is, around the frame or what is selected.
                'html[data-louvre-edit] body:focus{outline:none!important}'
            doc.documentElement.append(sheet)
            doc.documentElement.dataset['louvreEdit'] = ''
            for (const name of EVENTS) {
                globalThis.addEventListener(name, handle, { capture: true, signal: off.signal })
            }
            globalThis.addEventListener('scroll', soon, { capture: true, passive: true, signal: off.signal })
            globalThis.addEventListener('resize', soon, { signal: off.signal })
            mode = { off, outlines: outlinesOn(doc), sheet, colors, tabbable: tabStop(doc.body) }
        }
        soon()
    }

    const draw = () => {
        if (!mode) {
            return
        }
        settled()
        if (selected && !shown(selected)) {
            selected = null
        }
        mode.outlines.draw(hovered && shown(hovered) ? hovered : null, selected, mode.colors)
        const now = selected && picked(selected)
        aim = now?.target ?? null
        const said = JSON.stringify(now)
        if (said !== told) {
            told = said
            send({ channel: CHANNEL, type: 'edit-selected', picked: now })
        }
    }

    const soon = () => {
        frame ||= requestAnimationFrame(() => {
            frame = 0
            draw()
        })
    }

    globalThis.addEventListener('load', () => {
        const again = early
        early = []
        for (const message of again) {
            set(message)
        }
    })

    return {
        hear(message) {
            // A map's page is the map kit's to click, and its words are its data's: nothing on it is edited by hand.
            const map = 'LouvreMap' in globalThis
            if (message.type === 'edit') {
                turn(message.on && !map, message.colors)
            } else if (message.type === 'edit-do') {
                if (mode) {
                    held = false
                    settled()
                    act(message.action)
                }
            } else if (map) {
                if (message.op) {
                    send({ channel: CHANNEL, type: 'edit-missed', id: message.id })
                }
            } else {
                set(message)
            }
        },
        touched: () => changes.touched(),
        settle,
        draw,
        place: (anchor) => changes.place(anchor),
    }
}

/** Make the page a stop for Tab, which it may have none of, so a keyboard comes back into it; return what undoes it. */
function tabStop(body: HTMLElement): () => void {
    const was = body.getAttribute('tabindex')
    body.setAttribute('tabindex', '0')
    return () => {
        if (was === null) {
            body.removeAttribute('tabindex')
        } else {
            body.setAttribute('tabindex', was)
        }
    }
}

/** What a key does to what is selected, or null for one that does nothing. */
function keyed(key: string, alt: boolean): Action | null {
    if (alt) {
        return key === 'ArrowUp' || key === 'ArrowDown' ? { kind: 'reorder', by: key === 'ArrowUp' ? -1 : 1 } : null
    }
    switch (key) {
        case 'ArrowUp': {
            return { kind: 'select', to: 'previous' }
        }
        case 'ArrowDown': {
            return { kind: 'select', to: 'next' }
        }
        case 'ArrowLeft': {
            return { kind: 'select', to: 'parent' }
        }
        case 'ArrowRight': {
            return { kind: 'select', to: 'child' }
        }
        case 'Enter': {
            return { kind: 'text' }
        }
        case 'Delete':
        case 'Backspace': {
            return { kind: 'hide' }
        }
        default: {
            return null
        }
    }
}

/** A new change's id, of its kind. */
function newId(kind: OpKind): string {
    return `${kind}-${Math.random().toString(36).slice(2, 12)}`
}
